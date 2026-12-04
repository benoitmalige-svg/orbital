# One-time copy of the newsletter archive's images from beehiiv to this site.
# Reads files/archive/sources.tsv (local_path<TAB>source_url), downloads each
# file that is not already in the repo. Run by .github/workflows/mirror-images.yml.
import csv, os, sys, time, urllib.request
ok = fail = skip = 0
with open('files/archive/sources.tsv') as f:
    for row in csv.reader(f, delimiter='\t'):
        if len(row) < 2:
            continue
        path, url = row[0], row[1]
        if os.path.exists(path) and os.path.getsize(path) > 0:
            skip += 1
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(req, timeout=120) as r:
                    data = r.read()
                with open(path, 'wb') as out:
                    out.write(data)
                ok += 1
                break
            except Exception as e:
                if attempt == 2:
                    fail += 1
                    print('FAIL', url, e, file=sys.stderr)
                time.sleep(2)
print(f'downloaded={ok} skipped={skip} failed={fail}')
