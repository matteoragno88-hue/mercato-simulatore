#!/usr/bin/env python3
"""Controllo automatico di mercato.json (20/12/2026).
Per ogni giorno del mese in corso fino a ieri (e anche oggi dopo le 18 ora italiana) devono esserci
24 valori di PUN orario e il PSV, e il PUN di un giorno non deve essere identico a quello del giorno prima.
Se qualcosa non va: scrive l'elenco in controllo.txt ed esce con errore (GitHub manda la mail di run fallito)."""
import json, datetime, sys
from zoneinfo import ZoneInfo

ora = datetime.datetime.now(ZoneInfo('Europe/Rome'))
oggi = ora.date()
ultimo = oggi if ora.hour >= 18 else oggi - datetime.timedelta(days=1)
G = json.load(open('mercato.json', encoding='utf8')).get('mercato_giornaliero', {})

def ok_num(x, lo, hi): return isinstance(x, (int, float)) and lo <= x <= hi
problemi = []
d = oggi.replace(day=1)
if ultimo < d:   # il 1° del mese prima delle 18 controllo il mese scorso
    d = (d - datetime.timedelta(days=1)).replace(day=1)
while d <= ultimo:
    k = d.isoformat(); v = G.get(k) or {}
    po = v.get('punOrario')
    if not isinstance(po, list) or len(po) != 24 or not all(ok_num(x, 0, 1.5) for x in po):
        problemi.append('%s: PUN orario mancante o incompleto' % k)
    else:
        prec = (G.get((d - datetime.timedelta(days=1)).isoformat()) or {}).get('punOrario')
        if prec == po:
            problemi.append('%s: PUN orario identico al giorno prima (copiato)' % k)
    if not ok_num(v.get('psv'), 0.1, 5):
        problemi.append('%s: PSV mancante' % k)
    d += datetime.timedelta(days=1)

if problemi:
    testo = ('Controllo automatico del %s (ora italiana): dati PUN/PSV mancanti o copiati.\n'
             'Il robot riprova da solo ogni ora; se il problema resta va sistemato.\n\n' % ora.strftime('%d/%m/%Y %H:%M')
             + '\n'.join('- ' + p for p in problemi))
    open('controllo.txt', 'w', encoding='utf8').write(testo)
    print(testo)
    sys.exit(1)
print('Controllo OK: tutti i giorni fino al %s hanno PUN orario (diverso dal giorno prima) e PSV.' % ultimo)
