import argparse, glob
from core import build
p=argparse.ArgumentParser()
p.add_argument('--input',default='config/verified/*.json')
p.add_argument('--output',default='site/data/offers.json')
p.add_argument('--report',default='diagnostics/coverage.json')
a=p.parse_args()
print('Verified active offers:',build(sorted(glob.glob(a.input)),a.output,a.report))
