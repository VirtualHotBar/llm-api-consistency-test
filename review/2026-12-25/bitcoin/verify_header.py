"""Check a detached OTS proof using the installed OTS library and two public block explorers.

Use the Python executable from the ots environment. This script only reads files.
No file data or file digest is sent. The only network queries are public block
heights, header IDs and chain tips. No full-node consensus validation is done.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

from bitcoin.core import CBlockHeader, b2lx
from opentimestamps.core.notary import BitcoinBlockHeaderAttestation, PendingAttestation
from opentimestamps.core.serialize import StreamDeserializationContext
from opentimestamps.core.timestamp import DetachedTimestampFile

HOSTS = ('blockstream.info', 'mempool.space')


def get(host, endpoint):
    with urlopen('https://' + host + '/api/' + endpoint, timeout=15) as resp:
        return resp.read(1024).decode('ascii').strip()


def verify(proof, data):
    with open(proof, 'rb') as fp:
        stamp = DetachedTimestampFile.deserialize(StreamDeserializationContext(fp))
    with open(data, 'rb') as fp:
        if stamp.file_hash_op.hash_fd(fp) != stamp.file_digest:
            raise ValueError('receipt does not match input')
    output = dict(receipt=Path(proof).name, digest_match=True, pending=[], bitcoin=[])
    for msg, att in stamp.timestamp.all_attestations():
        if isinstance(att, PendingAttestation):
            output['pending'].append(att.uri)
        if isinstance(att, BitcoinBlockHeaderAttestation):
            headers = []
            tips = {}
            for host in HOSTS:
                block_id = get(host, f'block-height/{att.height}')
                if len(block_id) != 64 or len(bytes.fromhex(block_id)) != 32:
                    raise ValueError('invalid block id')
                raw = get(host, f'block/{block_id}/header')
                header = CBlockHeader.deserialize(bytes.fromhex(raw))
                if b2lx(header.GetHash()) != block_id:
                    raise ValueError('unmatched block header')
                headers.append(raw)
                tips[host] = int(get(host, 'blocks/tip/height'))
            if len(set(headers)) != 1:
                raise ValueError('explorers disagree')
            block_time = att.verify_against_blockheader(msg, header)
            output['bitcoin'].append(dict(height=att.height, block_id=block_id,
                header=headers[0], block_time_utc=datetime.fromtimestamp(block_time, timezone.utc).isoformat(),
                checked_against_header=True, tips=tips, minimum_confirmations=min(tips.values())-att.height+1))
    output['checked_utc'] = datetime.now(timezone.utc).isoformat()
    print(json.dumps(output, indent=2))
    return 0 if output['bitcoin'] else 2


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('usage: check-ots.py RECEIPT.ots INPUT_FILE')
    raise SystemExit(verify(*sys.argv[1:]))
