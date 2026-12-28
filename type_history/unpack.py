#!/usr/bin/env python3
"""Put a file that left the browser as text pages (tw_type_write.js, TWT.save/show) together again.
usage: unpack.py <text with the TWTPAGE pages> <output folder>"""
import base64, gzip, hashlib, os, re, sys


def unpack(text):
    pages = re.findall(r'TWTPAGE\|([^|\s]+)\|([0-9a-f]{64})\|(\d+)\|(\d+)\|([\w-]*)\|END', text)
    if not pages:
        raise SystemExit('no pages found')
    name, sha, n = pages[0][0], pages[0][1], int(pages[0][3])
    got = {int(p[2]): p[4] for p in pages if p[:2] == (name, sha)}
    if sorted(got) != list(range(1, n + 1)):
        raise SystemExit(f'pages {sorted(got)} of {n}')
    b = ''.join(got[i] for i in range(1, n + 1))
    data = gzip.decompress(base64.urlsafe_b64decode(b + '=' * (-len(b) % 4)))
    if hashlib.sha256(data).hexdigest() != sha:
        raise SystemExit('SHA-256 differs: nothing written')
    return name, sha, data


if __name__ == '__main__':
    name, sha, data = unpack(open(sys.argv[1], encoding='utf-8').read())
    out = os.path.join(sys.argv[2], os.path.basename(name))
    with open(out, 'xb') as f:
        f.write(data)
    print('OK', out, len(data), sha)
