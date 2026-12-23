"""Check, offline, that one Arbitrum One transaction is inside data that one Ethereum block committed to.

usage: python3 -I read.py TRUSTED_SETUP [DIR]

The one value from the chain that you have to check yourself is facts.json "l1_block_hash":
compare it with any Ethereum node or explorer. From it, this script verifies the block header (and
so the block number and time), that the batch transaction is in the block, the blob hashes that
transaction signs, the blobs, and that the anchor transaction is in the batch. TRUSTED_SETUP (the
KZG parameters) is refused unless it has the sha256 written below; you also trust this code and the
libraries it imports. The two values under "from_l2_node" are compared with what the batch says and
are not verified. It exits 1 if a check fails.
"""
import hashlib, json, pathlib, sys
import brotli, ckzg, rlp
from eth_utils import keccak
from trie import HexaryTrie

D = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else pathlib.Path(__file__).parent)
F = json.loads((D / "facts.json").read_text())
L2 = F["from_l2_node"]
failed = []

# Arbitrum One SequencerInbox on Ethereum (docs.arbitrum.io, contract addresses).
SEQUENCER_INBOX = "0x1c479675ad559dc151f6ec7ed3fbf8cee79582b6"
# trusted_setup.txt of ethereum/c-kzg-4844 at commit a751e2d92abcd63b01d1400789789f5ea289a8b0.
SETUP_SHA256 = "d39b9f2d047cc9dca2de58f264b6a09448ccd34db967881a6713eacacf0f26b7"
if hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest() != SETUP_SHA256:
    sys.exit("FAIL the trusted setup file is not the expected one")


def check(label, ok):
    print(("ok   " if ok else "FAIL ") + label)
    if not ok:
        failed.append(label)


def number(raw):
    return int.from_bytes(raw, "big")


# 1. The header hashes to the trusted block hash; the number and time come from the header.
header_bytes = (D / "l1_header.rlp").read_bytes()
print(f"     trusted L1 block hash: {F['l1_block_hash']}")
check("block header hashes to the trusted L1 block hash", "0x" + keccak(header_bytes).hex() == F["l1_block_hash"])
header = rlp.decode(header_bytes)
tx_root, block, block_time = header[4], number(header[8]), number(header[11])
check(f"header block number is {F['l1_block']}", block == F["l1_block"])

# 2. The batch transaction is in that block.
batch_tx = (D / "l1_batch_tx.bin").read_bytes()
proof = rlp.decode((D / "l1_tx_proof.rlp").read_bytes())
included = False
for index in range(2000):
    try:
        if HexaryTrie.get_from_proof(tx_root, rlp.encode(index), proof) == batch_tx:
            included = True
            break
    except Exception:  # the proof does not cover this index
        pass
check("batch transaction is proven to be in the block (transactions root)", included)

# 3. What that transaction signs: the inbox, the batch number and the blob hashes (EIP-4844, type 3).
check("batch transaction is a blob transaction", batch_tx[:1] == b"\x03")
fields = rlp.decode(batch_tx[1:])
check("it is sent to the Arbitrum One sequencer inbox", "0x" + fields[5].hex() == SEQUENCER_INBOX)
check(f"its first argument is batch number {F['batch_number']}", number(fields[7][4:36]) == F["batch_number"])
versioned = fields[10]
blobs = [(D / f"blobs/blob{i}.bin").read_bytes() for i in range(3)]
check("it signs exactly three blob hashes", len(versioned) == 3)
setup = ckzg.load_trusted_setup(sys.argv[1], 0)
for i, (blob, expected) in enumerate(zip(blobs, versioned)):
    commitment = ckzg.blob_to_kzg_commitment(blob, setup)
    check(f"blob {i} matches the hash in the batch transaction", b"\x01" + hashlib.sha256(commitment).digest()[1:] == expected)

# 4. The anchor transaction is one of the batch's transactions.
tx = (D / "tx.bin").read_bytes()
check("tx.bin hashes to the anchor transaction hash", "0x" + keccak(tx).hex() == F["anchor_tx"])


def payload(blob):
    """Nitro blob decoding: 31 bytes per field element, then the spare 6 bits of each."""
    out = b"".join(blob[i * 32 + 1:(i + 1) * 32] for i in range(4096))
    acc = bits = 0
    spare = bytearray()
    for i in range(4096):
        acc |= blob[i * 32] << bits
        bits += 6
        if bits >= 8:
            spare.append(acc & 255)
            acc >>= 8
            bits -= 8
    return out + bytes(spare)


def signed_transactions(message):
    """Nitro L2 message: kind 4 is one signed transaction; kind 3 is a batch of messages,
    each with an 8-byte length."""
    if message[:1] == b"\x04":
        yield message[1:]
    elif message[:1] == b"\x03":
        at = 1
        while at + 8 <= len(message):
            size = int.from_bytes(message[at:at + 8], "big")
            yield from signed_transactions(message[at + 8:at + 8 + size])
            at += 8 + size


data = rlp.decode(b"".join(payload(b) for b in blobs), strict=False)
check("batch header byte says brotli", data[:1] == b"\x00")
segments = brotli.decompress(data[1:])

pos = time = l1_block = messages = 0
found = []
while pos < len(segments):
    head = segments[pos]
    if head < 0x80:
        start, size = pos, 1
    elif head < 0xB8:
        start, size = pos + 1, head - 0x80
    elif head < 0xC0:
        n = head - 0xB7
        start, size = pos + 1 + n, int.from_bytes(segments[pos + 1:pos + 1 + n], "big")
    else:
        sys.exit(f"unexpected RLP list at byte {pos}")
    segment, pos = segments[start:start + size], start + size
    if not segment:
        continue
    kind, body = segment[0], segment[1:]
    if kind in (3, 4):  # advance timestamp / advance L1 block number
        step = int.from_bytes(rlp.decode(body, strict=False), "big")
        time, l1_block = (time + step, l1_block) if kind == 3 else (time, l1_block + step)
    elif kind in (0, 1, 2):  # L2 message, compressed L2 message, delayed message
        if kind == 1:
            body = brotli.decompress(body)
        if kind < 2:
            for signed in signed_transactions(body):
                if signed == tx:
                    found.append((messages, time, l1_block))
        messages += 1

check(f"the signed transaction is exactly one of the batch's transactions ({len(found)} found, {messages} messages)", len(found) == 1)
if len(found) == 1:
    index, time, l1_block = found[0]
    print(f"     message index {index}, counting from zero")
    check(f"L2 time given by the batch ({time}) equals the L2 block time", time == L2["l2_block_time"])
    check(f"L1 block number given by the batch ({l1_block}) equals the one in the L2 receipt", l1_block == L2["l1_block_number_in_receipt"])
    print(f"     parent block {block}, time {block_time} (from the verified header): "
          f"{block_time - L2['l2_block_time']} s after the L2 time")
sys.exit(1 if failed else 0)
