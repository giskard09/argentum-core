# An anchor on a rollup: proving inclusion from the batch data (Arbitrum One)

The transaction `0xce34a07e547f670d7dbade05e42e164d869f126cd68e9504dba60214d51406cc` is ours. It has two candidate times:

| Time | Unix | Basis |
|---|---|---|
| L2 block 476360708 | 1782182521 | set by the sequencer |
| Ethereum block 25377401, which carries batch 1274841 | 1782182615 (94 s later) | slot time of the parent block |

The second time applies to the transaction only if that block committed to data that contains it. `read.py` checks this offline.

## What you have to trust

This code, the libraries in `requirements.txt`, the KZG trusted setup (the script refuses a file with a different sha256) and one value from the chain: the hash of Ethereum block 25377401, `0x79e46fdbbcca79795fe07c9ecc3500d4e5e10bfb4d063a7de45455742341c6d9` (`l1_block_hash` in `facts.json`). Compare it with any node or explorer you trust. From it the script verifies:

1. the block header, and so the block number and time;
2. that the batch transaction is in the block (a proof against the transactions root);
3. the sequencer inbox, the batch number and the three blob hashes that the transaction signs;
4. that the blobs match those hashes;
5. that the anchor transaction is one of the transactions in the batch.

The inbox address is written in the code. The L2 block time and the L1 block number in `from_l2_node` were read from an L2 node on 23 December 2026. The script compares them with what the batch says. It does not verify them.

## Run

Python 3.12 (the version used here):

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
curl -LO https://raw.githubusercontent.com/ethereum/c-kzg-4844/a751e2d92abcd63b01d1400789789f5ea289a8b0/src/trusted_setup.txt
sha256sum trusted_setup.txt   # d39b9f2d047cc9dca2de58f264b6a09448ccd34db967881a6713eacacf0f26b7
python3 -I read.py trusted_setup.txt
```

`output.txt` is the output of that run. The exit code is 1 if a check fails.

## Files

- `l1_header.rlp`, `l1_batch_tx.bin`, `l1_tx_proof.rlp`: the block header, the batch transaction as signed, and its inclusion proof, rebuilt from data read from public nodes.
- `blobs/`: the three blobs, taken from a public archive (api.blobscan.com). Ethereum nodes only have to serve blob data for 4096 epochs, about 18 days, so they are kept here. The script does not trust the archive.
- `tx.bin`: the signed anchor transaction, rebuilt from the fields a node returns.

## Limits

- The script does not check that the batch transaction succeeded, who sent it or which function it called. That the bytes existed does not depend on it.
- Depth is not computed. When read on 23 December 2026, public nodes reported block 26694820 as finalized, far above 25377401.
- Whether block 25377401 is on the canonical chain and final is not checked by the script; that is what comparing the block hash is for.
- The slot time is when the block was due. It does not say when the block was published, and how late a block can appear is not measured here.
- The decoder is a small one written for this case from Nitro's format, not Nitro's own code.
- One batch and one transaction were checked. The transaction is our own.
- The result shows that the transaction bytes existed by the block's time, not that what they anchor is true, and not that the transaction succeeded on L2.

Sources: Nitro's [blob decoding](https://github.com/OffchainLabs/nitro/blob/b72783f5a8cccaf59884d78a1b1c1c0a073fa631/util/blobs/blobs.go) and [batch format](https://github.com/OffchainLabs/nitro/blob/b72783f5a8cccaf59884d78a1b1c1c0a073fa631/arbstate/inbox.go).

Licensed under Apache 2.0, like the rest of this repository.
