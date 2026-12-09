"""Collects recent posts from the creators in scripts/feeds.json into feed.json.
Runs on GitHub Actions every few hours. Standard library only."""
import hashlib, html, json, re, time, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime

NS = {'atom': 'http://www.w3.org/2005/Atom', 'media': 'http://search.yahoo.com/mrss/',
      'itunes': 'http://www.itunes.com/dtds/podcast-1.0.dtd', 'content': 'http://purl.org/rss/1.0/modules/content/'}
MAX_AGE_DAYS, PER_SOURCE, TOTAL = 45, 5, 120

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (RiseFeedBot; personal reader)'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()

def clean(s, n):
    s = html.unescape(re.sub(r'<[^>]+>', ' ', s or ''))
    s = re.sub(r'\s+', ' ', s).strip()
    if len(s) > n:
        s = s[:n].rsplit(' ', 1)[0].rstrip(',.;:-') + '…'
    return s

def stamp(s):
    if not s:
        return 0
    s = s.strip()
    try:
        return int(parsedate_to_datetime(s).timestamp() * 1000)
    except Exception:
        pass
    try:
        return int(datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp() * 1000)
    except Exception:
        return 0

def find_img(el, raw):
    for path in ('media:group/media:thumbnail', 'media:thumbnail'):
        m = el.find(path, NS)
        if m is not None and m.get('url'):
            return m.get('url')
    m = el.find('media:content', NS)
    if m is not None and re.search(r'\.(jpe?g|png|webp)', m.get('url') or '', re.I):
        return m.get('url')
    e = el.find('enclosure')
    if e is not None and (e.get('type') or '').startswith('image'):
        return e.get('url')
    i = el.find('itunes:image', NS)
    if i is not None and i.get('href'):
        return i.get('href')
    m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', raw or '')
    return html.unescape(m.group(1)) if m else None

def parse(src):
    root = ET.fromstring(get(src['url']))
    out, ch = [], root.find('channel')
    if ch is not None:
        chimg = None
        ci = ch.find('itunes:image', NS)
        if ci is not None:
            chimg = ci.get('href')
        for it in ch.findall('item')[:10]:
            raw = it.findtext('content:encoded', default='', namespaces=NS) or it.findtext('description', default='')
            enc = it.find('enclosure')
            kind = 'podcast' if enc is not None and (enc.get('type') or '').startswith('audio') else 'article'
            out.append(dict(title=clean(it.findtext('title'), 150), summary=clean(it.findtext('description') or raw, 220),
                            url=(it.findtext('link') or '').strip(), ts=stamp(it.findtext('pubDate')),
                            img=find_img(it, raw) or (chimg if kind == 'podcast' else None), kind=kind))
    else:
        for en in root.findall('atom:entry', NS)[:10]:
            link = en.find("atom:link[@rel='alternate']", NS)
            if link is None:
                link = en.find('atom:link', NS)
            url = link.get('href') if link is not None else ''
            desc = en.findtext('media:group/media:description', default='', namespaces=NS) or \
                en.findtext('atom:summary', default='', namespaces=NS) or en.findtext('atom:content', default='', namespaces=NS)
            out.append(dict(title=clean(en.findtext('atom:title', default='', namespaces=NS), 150), summary=clean(desc, 220),
                            url=url, ts=stamp(en.findtext('atom:published', default='', namespaces=NS) or en.findtext('atom:updated', default='', namespaces=NS)),
                            img=find_img(en, ''), kind='video' if 'youtube.com' in url or 'youtu.be' in url else 'article'))
    return out

def main():
    sources = json.load(open('scripts/feeds.json'))
    cutoff = (time.time() - MAX_AGE_DAYS * 86400) * 1000
    items, status = [], []
    for s in sources:
        try:
            got = [i for i in parse(s) if i['title'] and i['url'].startswith('http') and i['ts'] >= cutoff]
            got.sort(key=lambda i: -i['ts'])
            got = got[:PER_SOURCE]
            for i in got:
                i.update(id='L' + hashlib.sha1(i['url'].encode()).hexdigest()[:12], src=s['id'], name=s['name'], cat=s['cat'])
            items += got
            status.append(dict(id=s['id'], name=s['name'], cat=s['cat'], ok=True, count=len(got)))
            print(f"ok   {s['name']}: {len(got)}")
        except Exception as e:
            status.append(dict(id=s['id'], name=s['name'], cat=s['cat'], ok=False, count=0))
            print(f"FAIL {s['name']}: {e}")
    items.sort(key=lambda i: -i['ts'])
    json.dump(dict(updated=int(time.time() * 1000), sources=status, items=items[:TOTAL]),
              open('feed.json', 'w'), ensure_ascii=False, separators=(',', ':'))

if __name__ == '__main__':
    main()
