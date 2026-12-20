#!/usr/bin/env python3
"""Aggiorna mercato.json con PUN orario e PSV giornaliero.
20/12/2026: fonte principale = API ufficiali GME (esiti MGP e MGP-GAS); pun-oggi.it e quifinanza.it solo di riserva.
Il controllo finale (giorni mancanti o copiati) e' in scripts/controlla_mercato.py.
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

# --- 20/12/2026: FONTE UFFICIALE GME (stesse API usate dal sito gme.mercatoelettrico.org).
#     Prima il PUN veniva da pun-oggi.it: dopo le 13 la home mostra gia' i valori di DOMANI ma il titolo dice ancora OGGI,
#     quindi molti giorni erano salvati con i valori del giorno dopo (es. 2-6/12, 15-19/12) e alcuni risultavano doppi.
#     Il PSV veniva da quifinanza.it, la cui tabella e' ferma all'11/12: da li' in poi nessun PSV.
#     Ora: PUN orario = esiti MGP GME (zona PUN, granularita' oraria); PSV giornaliero = esiti MGP-GAS GME,
#     media ponderata sui volumi dei prodotti giornalieri del giorno + prodotto weekend (volume diviso sui 2 giorni),
#     convertita in €/Smc con 0,0107 (stesso metodo con cui quifinanza dava i valori 1-11/12: coincidono al millesimo).
import http.cookiejar
FONTE_PUN_GME = 'GME esiti MGP, PUN orario'
FONTE_PSV_GME = 'GME esiti MGP-GAS (media ponderata prodotti giornalieri + weekend, x0,0107 €/Smc)'

def gme_sessione(pagina):
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    r = urllib.request.Request(pagina, headers={'User-Agent': UA_BROWSER, 'Accept-Language': 'it-IT,it;q=0.9'})
    h = op.open(r, timeout=40).read().decode('utf8', 'replace')
    tok = re.search(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"', h)
    mod = re.search(r'"ModuleId":(\d+),[^<]*?"routingWebAPI":"([^"]+)","TabId":(\d+)', h)
    if not tok or not mod: raise RuntimeError('pagina GME senza token/modulo')
    def api(metodo, **par):
        u = 'https://gme.mercatoelettrico.org' + mod.group(2) + metodo + '?' + '&'.join('%s=%s' % kv for kv in par.items())
        rq = urllib.request.Request(u, headers={'User-Agent': UA_BROWSER, 'Accept': 'application/json', 'ModuleId': mod.group(1),
                                                'TabId': mod.group(3), 'RequestVerificationToken': tok.group(1), 'Referer': pagina})
        return json.loads(op.open(rq, timeout=40).read().decode('utf8'))
    return api
UA_BROWSER = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36'
def iso(s): s = str(s); return '%s-%s-%s' % (s[:4], s[4:6], s[6:8])
inizio_finestra = (oggi.replace(day=1) - datetime.timedelta(days=1)).replace(day=1)   # primo giorno del mese scorso
pun_gme_ok = set()

# --- PUN orario ufficiale GME (dal 1° del mese scorso fino a domani; domani esce verso le 13)
try:
    api = gme_sessione('https://gme.mercatoelettrico.org/it-it/Home/Esiti/Elettricita/MGP/Esiti/PUN')
    righe = api('item/GetMEPrezzi', DataInizio=inizio_finestra.strftime('%Y%m%d'), DataFine=domani.strftime('%Y%m%d'),
                Granularita='h', Mercato='MGP', Zona='PUN', Tipologia='PUN')
    ore = {}
    for x in righe:
        ore.setdefault(iso(x['df']), {})[int(x['h'])] = float(x['p']) / 1000
    for k, hh in sorted(ore.items()):
        n = len(hh); v = [hh[i] for i in sorted(hh)]
        if n == 25: v = v[:2] + [(v[2] + v[3]) / 2] + v[4:]      # giorno del cambio ora (ottobre): 25 ore -> 24
        elif n == 23: v = v[:2] + [v[1]] + v[2:]                # cambio ora di marzo: 23 ore -> 24
        if len(v) != 24 or not all(num(p, 0, 1.5) for p in v): log.append('PUN GME %s scartato (%d ore)' % (k, n)); continue
        v = [round(p, 5) for p in v]
        d = G.setdefault(k, {})
        if d.get('punOrario') != v and d.get('punOrario'): log.append('PUN %s corretto con GME' % k)
        d['punOrario'] = v; d['fontePun'] = FONTE_PUN_GME; pun_gme_ok.add(k)
    log.append('PUN GME: %d giorni (ultimo %s)' % (len(pun_gme_ok), max(pun_gme_ok) if pun_gme_ok else '-'))
except Exception as e:
    log.append('PUN GME errore: %s' % e)

# --- Riserva PUN (solo se il GME non risponde): pun-oggi.it, ma SOLO per giorni mancanti e con 3 controlli:
#     data nel titolo = giorno voluto, media nel titolo = media dei valori orari, valori diversi da tutti gli altri giorni salvati.
def pun_oggi_riserva(url, giorno, parola):
    if giorno.isoformat() in pun_gme_ok or (G.get(giorno.isoformat()) or {}).get('punOrario'): return
    try:
        h = get(url)
        t = re.search(r'<title>PUN %s,\s*(\d{1,2})\s+([a-zà]+):\s*([\d.]+,\d+)' % parola, h, re.I)
        if not t or int(t.group(1)) != giorno.day or t.group(2).lower() != MESI[giorno.month - 1]:
            log.append('riserva PUN %s: data della pagina diversa' % giorno); return
        vals = {int(a): float(b.replace('.', '').replace(',', '.')) / 1000
                for a, b in re.findall(r'data-strip="(\d+)"\s+title="[^"]*·\s*([\d.]+,\d+)\s*€/MWh"', h)}
        if len(vals) != 24: return
        po = [round(vals[i], 5) for i in range(24)]
        media_tit = float(t.group(3).replace('.', '').replace(',', '.')) / 1000
        if abs(sum(po) / 24 - media_tit) > 0.0006:
            log.append('riserva PUN %s: media del titolo diversa dai valori orari, scartato' % giorno); return
        if any(isinstance(v, dict) and v.get('punOrario') == po for v in G.values()):
            log.append('riserva PUN %s: valori uguali a un altro giorno, scartato' % giorno); return
        if all(num(x, 0, 1.5) for x in po):
            d = G.setdefault(giorno.isoformat(), {}); d['punOrario'] = po; d['fontePun'] = 'pun-oggi.it (riserva, GME non raggiungibile)'
            log.append('PUN %s da riserva pun-oggi.it' % giorno)
    except Exception as e:
        log.append('riserva PUN errore: %s' % e)
if not pun_gme_ok:
    pun_oggi_riserva('https://pun-oggi.it/pun-ieri/', oggi - datetime.timedelta(days=1), 'ieri')
    pun_oggi_riserva('https://pun-oggi.it/', oggi, 'oggi')

# --- PSV giornaliero ufficiale GME MGP-GAS: tutti i giorni del mese in corso fino a oggi + giorni mancanti del mese scorso
def settimana_iso_weekend(y, w):
    lun = datetime.date.fromisocalendar(y, w, 1)
    return [lun + datetime.timedelta(days=5), lun + datetime.timedelta(days=6)]
psv_gme_ok = set()
try:
    giorni = [oggi.replace(day=1) + datetime.timedelta(days=i) for i in range(oggi.day)]
    dd = inizio_finestra
    while dd < oggi.replace(day=1):
        if not num((G.get(dd.isoformat()) or {}).get('psv'), 0.1, 5): giorni.append(dd)
        dd += datetime.timedelta(days=1)
    sessioni = sorted({g - datetime.timedelta(days=i) for g in giorni for i in range(1, 5)})
    api = gme_sessione('https://gme.mercatoelettrico.org/it-it/Home/Esiti/Gas/MGP-GAS/Esiti')
    acc, lette = {}, set()
    for s in sessioni:
        try:
            r = api('item/GetGasEsitiMGAS', DataSessione=s.strftime('%Y%m%d'), Mercato='MGP')
        except Exception:
            continue
        if not isinstance(r, list): continue
        lette.add(s)
        for x in r:
            p, vol, prod = x.get('prezzoRiferimento'), x.get('volumiMWh'), str(x.get('prodotto', ''))
            if p is None or not vol: continue
            g1 = re.fullmatch(r'MGP-(\d{4}-\d\d-\d\d)', prod); g2 = re.fullmatch(r'WE-(\d{4})-(\d+)', prod)
            if g1: per = [(datetime.date.fromisoformat(g1.group(1)), vol)]
            elif g2: per = [(g, vol / 2) for g in settimana_iso_weekend(int(g2.group(1)), int(g2.group(2)))]
            else: continue
            for g, v in per:
                a = acc.setdefault(g, [0.0, 0.0]); a[0] += float(p) * v; a[1] += v
    for g in giorni:
        # il giorno si scrive solo se tutte le sessioni dei 4 giorni prima sono state lette (niente medie a meta')
        if g not in acc or any((g - datetime.timedelta(days=i)) not in lette for i in range(1, 5)): continue
        v = round(acc[g][0] / acc[g][1] * 0.0107, 5)
        if not num(v, 0.1, 5): continue
        d = G.setdefault(g.isoformat(), {})
        d['psv'] = v; d['fontePsv'] = FONTE_PSV_GME; psv_gme_ok.add(g.isoformat())
    log.append('PSV GME: %d giorni (ultimo %s)' % (len(psv_gme_ok), max(psv_gme_ok) if psv_gme_ok else '-'))
except Exception as e:
    log.append('PSV GME errore: %s' % e)

# --- Riserva PSV (solo giorni non coperti dal GME): tabella quifinanza.it, mai sopra un valore GME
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
        if k.isoformat() in psv_gme_ok or k > oggi: continue
        d = G.setdefault(k.isoformat(), {})
        if 'psv' not in d: d['psv'] = v; d['fontePsv'] = 'quifinanza.it (riserva)'; n += 1
    log.append('PSV riserva quifinanza: %d giorni' % n)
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
    if v:
        f = [x for x in (v.get('fontePun') or ('pun-oggi.it' if v.get('punOrario') else ''),
                         v.get('fontePsv') or ('quifinanza.it' if v.get('psv') is not None else '')) if x]
        v['fonte'] = ' / '.join(dict.fromkeys(f))
G = {k: v for k, v in G.items() if v}
lim = (oggi - datetime.timedelta(days=60)).isoformat()
m['mercato_giornaliero'] = {k: v for k, v in G.items() if k >= lim}
m['aggiornato'] = max(m['mercato_giornaliero']) if m['mercato_giornaliero'] else m.get('aggiornato', '')
json.dump(m, open('mercato.json', 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
print(' | '.join(log))
