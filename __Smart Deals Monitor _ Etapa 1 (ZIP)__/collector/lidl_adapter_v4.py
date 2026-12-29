#!/usr/bin/env python3
"""Lidl V4: inspect campaign/product validity and Lidl Plus evidence, fail closed.
Input: V3 candidate JSON. Output: diagnostic JSON; NEVER publishes offers.
Requires: pip install playwright; python -m playwright install chromium
"""
import argparse
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

HOST = 'www.lidl.pt'
DATE = r'(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)'
DATE_RE = re.compile(DATE)
RANGE_RE = re.compile(r'(?:de\s+)?' + DATE + r'\s*(?:a|até|ao|[-–])\s*' + DATE, re.I)
PLUS_RE = re.compile(r'\b(?:exclusiv[oa]\s+(?:com|para)\s+)?Lidl\s*Plus\b', re.I)

def official(url):
    p = urlparse(url)
    return p.scheme == 'https' and p.hostname == HOST and not p.username and not p.password

def dates_from(text):
    results = []
    for m in RANGE_RE.finditer(text):
        try:
            a = date(int(m[3]), int(m[2]), int(m[1]))
            b = date(int(m[6]), int(m[5]), int(m[4]))
            if a <= b and (b-a).days <= 31:
                results.append({'from': a.isoformat(), 'to': b.isoformat(), 'evidence': text[max(0,m.start()-55):m.end()+55].strip()[:220]})
        except ValueError:
            pass
    return results

def open_text(page, url):
    if not official(url):
        raise ValueError('Non-official URL')
    response = page.goto(url, wait_until='domcontentloaded', timeout=30000)
    if not response or response.status >= 400:
        raise RuntimeError(f'HTTP {response.status if response else "no response"}')
    page.locator('body').wait_for(state='visible', timeout=10000)
    page.wait_for_timeout(1200)
    return page.locator('body').inner_text(timeout=10000)

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--candidates', required=True)
    ap.add_argument('--output', default='diagnostics/lidl-v4-review.json')
    ap.add_argument('--max-products', type=int, default=10)
    args = ap.parse_args()
    if not 1 <= args.max_products <= 20:
        ap.error('--max-products must be 1..20')
    source = json.loads(Path(args.candidates).read_text(encoding='utf-8'))
    campaign = source.get('campaign')
    if not official(campaign or ''):
        ap.error('Campaign must be an official Lidl HTTPS URL')
    result = {'observed_at': datetime.now(timezone.utc).isoformat(), 'campaign': campaign,
              'campaign_date_ranges_observed': [], 'offers': [], 'warnings': [],
              'published': False, 'policy': 'No validity or Lidl Plus condition inferred from generic campaign/footer text.'}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(locale='pt-PT', timezone_id='Europe/Lisbon')
        page = context.new_page()
        try:
            campaign_text = open_text(page, campaign)
            result['campaign_date_ranges_observed'] = dates_from(campaign_text)[:15]
        except Exception as exc:
            result['warnings'].append(f'Campaign: {type(exc).__name__}: {exc}')
        for offer in source.get('offers', [])[:args.max_products]:
            row = dict(offer)
            row.update({'valid_from': None, 'expires': None, 'lidl_plus_required': None,
                        'status': 'pending_validity', 'evidence': {}, 'review_reasons': []})
            try:
                url = offer.get('source_url', '')
                text = open_text(page, url)
                # Date ranges must be tied to a product-specific labelled section;
                # body-wide campaign dates are not sufficient proof of product validity.
                lines = text.splitlines()
                relevant = []
                for idx, line in enumerate(lines):
                    if re.search(r'validade|válid[oa]|disponível\s+(?:de|até)|promoção\s+válida', line, re.I):
                        relevant.append(' '.join(lines[max(0,idx-1):idx+3]))
                ranges = [d for passage in relevant for d in dates_from(passage)]
                unique = {(d['from'],d['to']) for d in ranges}
                if len(unique) == 1:
                    d = ranges[0]
                    row['valid_from'], row['expires'] = d['from'], d['to']
                    row['evidence']['product_validity'] = d['evidence']
                else:
                    row['review_reasons'].append('No unique product-specific validity date range')
                # Never infer membership requirements from footer/general mentions.
                # Only accept an explicit offer condition near the product heading.
                heading = offer.get('product', '')
                at = text.lower().find(heading.lower()) if heading else -1
                section = text[at:at+450] if at >= 0 else ''
                condition = re.search(r'(?:preço\s+(?:com|exclusivo)|exclusiv[oa]\s+(?:com|para))\s+Lidl\s*Plus', section, re.I)
                if condition:
                    row['lidl_plus_required'] = True
                    row['evidence']['lidl_plus'] = condition.group(0)
                else:
                    row['review_reasons'].append('Lidl Plus condition not established (unknown, not false)')
                if row['valid_from'] and row['expires']:
                    row['status'] = 'candidate_for_review'
            except Exception as exc:
                row['review_reasons'].append(f'{type(exc).__name__}: {exc}')
            result['offers'].append(row)
        context.close()
        browser.close()
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({'inspected':len(result['offers']), 'dated':sum(bool(x['expires']) for x in result['offers']),
                      'pending':sum(x['status']=='pending_validity' for x in result['offers']),
                      'published':False, 'output':str(path), 'warnings':result['warnings']}, ensure_ascii=False))

if __name__ == '__main__':
    main()
