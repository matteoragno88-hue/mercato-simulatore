#!/usr/bin/env python3
"""Aggiorna mercato.json con PUN orario (pun-oggi.it) e PSV giornaliero (quifinanza.it).
Versione migliorata (25/11/2026):
 - il PUN viene salvato sia quando la pagina mostra OGGI sia quando mostra già DOMANI (dopo le 13 il GME pubblica il giorno dopo);
 - il PSV mensile del mese appena chiuso, se manca il dato ufficiale, viene calcolato come media dei giorni (segnato come stima);
 - se una fonte non risponde o i dati non sono plausibili, quel dato viene saltato (come prima).
Solo libreria standard."""
import json, re, html, datetime, urllib.request
from zoneinfo import ZoneInfo

UA = 'Mozilla/5.0 (compatible; mercato-simulatore/1.1)'
def get(url):
    r = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'it-IT,it;q=0.9'})
    return urllib.request.urlopen(r, timeout=40).read().decode('utf8', 'replace')
def num(x, lo, hi): return isinstance(x, (int, float)) and lo <= x <= hi

oggi = datetime.datetime.now(ZoneInfo('Europe/Rome')).date()
domani = oggi + datetime.timedelta(days=1)
MESI = ['gennaio','febbraio','marzo','aprile','maggio','giugno','luglio','agosto','settembre','ottobre','novembre','dicembre']
m = json.load(open('mercato.json', encoding='utf8'))
G = m.setdefault('mercato_giornaliero', {})
log = []

# --- PUN orario (oggi oppure domani, secondo la data che la pagina mostra)
try:
    h = get('https://pun-oggi.it/')
    t = re.search(r'<title>PUN oggi,\s*(\d{1,2})\s+([a-zà]+)', h, re.I)
    data_pag = None
    if t:
        for cand in (oggi, domani):
            if int(t.group(1)) == cand.day and MESI[cand.month - 1] == t.group(2).lower():
                data_pag = cand
    vals = {int(a): float(b.replace('.', '').replace(',', '.')) / 1000
            for a, b in re.findall(r'data-strip="(\d+)"\s+title="[^"]*·\s*([\d.]+,\d+)\s*€/MWh"', h)}
    po = [round(vals[i], 5) for i in range(24)] if len(vals) == 24 else None
    if data_pag and po and all(num(x, 0, 1.5) for x in po):
        d = G.setdefault(data_pag.isoformat(), {}); d['punOrario'] = po; log.append('PUN orario ' + data_pag.isoformat())
    else:
        log.append('PUN saltato (data/valori non validi)')
except Exception as e:
    log.append('PUN errore: %s' % e)

# --- PSV giornaliero (tabella ultimi giorni: recupera anche i giorni saltati)
try:
    h = get('https://quifinanza.it/osservatorio-prezzi/prezzo-psv-gas-oggi/919996/amp/')
    t = html.unescape(re.sub(r'<[^>]+>', ' ', re.sub(r'<script.*?</script>|<style.*?</style>', '', h, flags=re.S)))
    # 28/11/2026: la tabella ora scrive "27/11/2026 0,991 +1,1%" (unità solo nell'intestazione): accetto entrambi i formati
    righe = re.findall(r'(\d{2})/(\d{2})/(\d{4})\s+(\d+,\d+)(?:\s*euro/Smc)?(?=\s|$)', t)
    if not righe:
        # riserva: frase "relativo al 27 Novembre 2026 ... pari a 0,991 euro/Smc"
        f = re.search(r'relativo al (\d{1,2}) ([A-Za-zà]+) (\d{4})[^.]{0,120}?pari a (\d+,\d+) euro/Smc', t)
        if f and f.group(2).lower() in MESI:
            righe = [('%02d' % int(f.group(1)), '%02d' % (MESI.index(f.group(2).lower()) + 1), f.group(3), f.group(4))]
    n = 0
    for gg, mm, aa, v in righe[:20]:
        try: k = datetime.date(int(aa), int(mm), int(gg))
        except ValueError: continue
        v = float(v.replace(',', '.'))
        if not num(v, 0.1, 5) or k > domani: continue
        d = G.setdefault(k.isoformat(), {})
        if 'psv' not in d or (oggi - k).days <= 5: d['psv'] = v; n += 1
    log.append('PSV: %d giorni' % n)
except Exception as e:
    log.append('PSV errore: %s' % e)

# --- PSV mensile del mese chiuso: se manca il dato ufficiale, media dei giorni disponibili (stima)
try:
    primo = oggi.replace(day=1); mese_prec = (primo - datetime.timedelta(days=1))
    chiave = mese_prec.strftime('%Y-%m')
    P = m.setdefault('mercato_psv', {})
    if chiave not in P:
        vals = [v['psv'] for k, v in G.items() if k.startswith(chiave) and isinstance(v, dict) and num(v.get('psv'), 0.1, 5)]
        if len(vals) >= 15:
            P[chiave] = {'valore': round(sum(vals) / len(vals), 6), 'fonte': 'stima: media PSV giornalieri quifinanza.it (%d giorni)' % len(vals)}
            log.append('PSV mensile stimato ' + chiave)
except Exception as e:
    log.append('PSV mensile errore: %s' % e)

for k, v in G.items():
    if v: v['fonte'] = 'pun-oggi.it (GME MGP) / quifinanza.it'
G = {k: v for k, v in G.items() if v}
lim = (oggi - datetime.timedelta(days=60)).isoformat()
m['mercato_giornaliero'] = {k: v for k, v in G.items() if k >= lim}
m['aggiornato'] = max(m['mercato_giornaliero']) if m['mercato_giornaliero'] else m.get('aggiornato', '')
json.dump(m, open('mercato.json', 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
print(' | '.join(log))
