#!/usr/bin/env python3
"""Aggiorna mercato.json con PUN orario (pun-oggi.it) e PSV giornaliero (quifinanza.it).
Versione migliorata (25/11/2026):
 - il PUN viene salvato sia quando la pagina mostra OGGI sia quando mostra già DOMANI (dopo le 13 il GME pubblica il giorno dopo);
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

# --- 02/12/2026: niente mesi stimati. Un PSV mensile senza il PUN dello stesso mese faceva scegliere al gestionale un mese incompleto
#     e spariva la luce variabile. Restano solo i valori mensili ufficiali; qui si tolgono le stime gia' inserite.
P = m.get('mercato_psv', {})
for k in [k for k, v in P.items() if isinstance(v, dict) and str(v.get('fonte', '')).startswith('stima: media PSV giornalieri')]:
    del P[k]; log.append('tolta stima PSV ' + k)

# --- 14/12/2026: MESI AUTOMATICI. Ogni mese finito entra da solo in mercato_pun e mercato_psv (mai sovrascritti i valori ufficiali gia' presenti).
#     PUN per fasce: PDF ufficiale GME "Prezzo medio per fasce" (pubblicato i primi giorni del mese dopo).
#     Se al giorno 4 il PDF non c'e' ancora: media dei PUN orari salvati qui (fonte "calcolo ..."), poi sostituita dal dato GME appena esce.
#     PSV mensile: tabella indice PSV di A2A; se manca, dal giorno 4 media dei PSV giornalieri (fonte "calcolo ...").
#     Il PSV di un mese si scrive solo se c'e' anche il PUN dello stesso mese (regola del 02/12).
MESI_CAP = [x.capitalize() for x in MESI]
def mese_prec(d):
    p = d.replace(day=1) - datetime.timedelta(days=1); return p.year, p.month
def pasqua(y):
    a=y%19;b=y//100;c=y%100;d=b//4;e=b%4;f=(b+8)//25;g=(b-f+1)//3;h=(19*a+b-d-g+15)%30;i=c//4;k=c%4
    l=(32+2*e+2*i-h-k)%7;mm=(a+11*h+22*l)//451;mese=(h+l-7*mm+114)//31;gg=((h+l-7*mm+114)%31)+1
    return datetime.date(y, mese, gg)
def festivo(d):
    return (d.month, d.day) in {(1,1),(1,6),(4,25),(5,1),(6,2),(8,15),(11,1),(12,8),(12,25),(12,26)} or d == pasqua(d.year) + datetime.timedelta(days=1)
def fascia(d, h):
    if d.weekday() == 6 or festivo(d): return 2
    if d.weekday() == 5: return 1 if 7 <= h < 23 else 2
    return 0 if 8 <= h < 19 else (1 if h == 7 or 19 <= h < 23 else 2)

PUN = m.setdefault('mercato_pun', {}); P = m.setdefault('mercato_psv', {})
def da_calcolo(v): return isinstance(v, dict) and str(v.get('fonte', '')).startswith('calcolo')

def pun_gme(y, mo):
    try:
        import io
        from pypdf import PdfReader
    except Exception as e:
        log.append('pypdf mancante: %s' % e); return None
    nome = MESI_CAP[mo - 1]
    ny, nm = (y + 1, 1) if mo == 12 else (y, mo + 1)
    for gg in range(1, 11):
        url = 'https://gme.mercatoelettrico.org/Portals/0/Documents/it-IT/%04d%02d%02dPrezzomedioperfasce%s%d.pdf' % (ny, nm, gg, nome, y)
        try:
            r = urllib.request.Request(url, headers={'User-Agent': UA})
            b = urllib.request.urlopen(r, timeout=40).read()
            if not b.startswith(b'%PDF'): continue
            t = ' '.join((p.extract_text() or '') for p in PdfReader(io.BytesIO(b)).pages)
            if nome.lower() not in t.lower() or str(y) not in t: continue
            v = re.findall(r'\((\d+)\s*ore\)\s*([\d.]+,\d+)', t)
            if len(v) < 3: continue
            f = [round(float(x[1].replace('.', '').replace(',', '.')) / 1000, 5) for x in v[:3]]
            if all(num(x, 0.01, 1.5) for x in f):
                return {'f1': f[0], 'f2': f[1], 'f3': f[2],
                        'fonte': 'GME, Prezzo medio per fasce %s %d (%s): F1 %s, F2 %s, F3 %s €/MWh (inserito automaticamente dal robot)' % (nome.lower(), y, url, v[0][1], v[1][1], v[2][1])}
        except Exception:
            continue
    return None

def pun_calcolo(y, mo):
    s = [[], [], []]; giorni = 0
    for k, v in G.items():
        try: d = datetime.date.fromisoformat(k)
        except ValueError: continue
        if d.year != y or d.month != mo or not v or not isinstance(v.get('punOrario'), list) or len(v['punOrario']) != 24: continue
        giorni += 1
        for h, p in enumerate(v['punOrario']): s[fascia(d, h)].append(p)
    if giorni < 25 or not all(s): return None
    f = [round(sum(a) / len(a), 5) for a in s]
    return {'f1': f[0], 'f2': f[1], 'f3': f[2], 'fonte': 'calcolo: media dei PUN orari GME di %d giorni salvati dal robot (provvisorio, sostituito dal PDF GME appena pubblicato)' % giorni}

def psv_a2a(y, mo):
    try:
        h = get('https://www.a2a.it/assistenza/tutela-cliente/indici/indice-psv')
        t = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', re.sub(r'<script.*?</script>', '', h, flags=re.S)))
        f = re.search(r'%s %d (\d,\d{3,6})' % (MESI_CAP[mo - 1], y), t)
        if f:
            v = float(f.group(1).replace(',', '.'))
            if num(v, 0.1, 5): return {'valore': v, 'fonte': 'A2A indice PSV %s %d (www.a2a.it/assistenza/tutela-cliente/indici/indice-psv), inserito automaticamente dal robot' % (MESI[mo - 1], y)}
    except Exception as e:
        log.append('A2A PSV errore: %s' % e)
    return None

def psv_calcolo(y, mo):
    v = [x['psv'] for k, x in G.items() if k.startswith('%04d-%02d' % (y, mo)) and x and num(x.get('psv'), 0.1, 5)]
    if len(v) < 15: return None
    return {'valore': round(sum(v) / len(v), 6), 'fonte': 'calcolo: media di %d PSV giornalieri (provvisorio, sostituito dal dato A2A appena pubblicato)' % len(v)}

import os, sys
if os.environ.get('VERIFICA'):
    y, mo = map(int, os.environ['VERIFICA'].split('-'))
    print('VERIFICA', y, mo, '\nGME:', pun_gme(y, mo), '\nCALCOLO PUN:', pun_calcolo(y, mo), '\nA2A:', psv_a2a(y, mo), '\nCALCOLO PSV:', psv_calcolo(y, mo), '\nfestivi dic:', [d for d in range(1, 32) if festivo(datetime.date(2026, 12, d))], 'pasquetta 2027:', pasqua(2027) + datetime.timedelta(days=1), '\n', log)
    sys.exit(0)

try:
    y, mo = mese_prec(oggi); chiave = '%04d-%02d' % (y, mo)
    if chiave not in PUN or da_calcolo(PUN[chiave]):
        v = pun_gme(y, mo)
        if v: PUN[chiave] = v; log.append('PUN mensile %s da GME' % chiave)
        elif chiave not in PUN and oggi.day >= 4:
            v = pun_calcolo(y, mo)
            if v: PUN[chiave] = v; log.append('PUN mensile %s calcolato' % chiave)
            else: log.append('PUN mensile %s non ancora disponibile' % chiave)
    if chiave in PUN and (chiave not in P or da_calcolo(P[chiave])):
        v = psv_a2a(y, mo)
        if v: P[chiave] = v; log.append('PSV mensile %s da A2A' % chiave)
        elif chiave not in P and oggi.day >= 4:
            v = psv_calcolo(y, mo)
            if v: P[chiave] = v; log.append('PSV mensile %s calcolato' % chiave)
except Exception as e:
    log.append('mesi automatici errore: %s' % e)

for k, v in G.items():
    if v: v['fonte'] ='pun-oggi.it (GME MGP) / quifinanza.it'
G = {k: v for k, v in G.items() if v}
lim = (oggi - datetime.timedelta(days=60)).isoformat()
m['mercato_giornaliero'] = {k: v for k, v in G.items() if k >= lim}
m['aggiornato'] = max(m['mercato_giornaliero']) if m['mercato_giornaliero'] else m.get('aggiornato', '')
json.dump(m, open('mercato.json', 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
print(' | '.join(log))
