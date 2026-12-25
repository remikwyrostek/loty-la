"""Pobiera ceny lotów Polska -> Los Angeles z publicznego serwera Kiwi.com i zapisuje site/data.json."""
import datetime as T, json, pathlib, sys, time, urllib.request
from zoneinfo import ZoneInfo

# --- Tu zmienisz podróż ---
CEL = 'LAX'
WYLOT_OD, WYLOT_DO = T.date(2027, 9, 1), T.date(2027, 9, 16)
NOCY_OD, NOCY_DO = 13, 21
MIASTA = {'WAW': 'Warszawa', 'KRK': 'Kraków', 'GDN': 'Gdańsk', 'WRO': 'Wrocław', 'KTW': 'Katowice', 'POZ': 'Poznań'}
MAX_LOT_TAM = 22 * 3600  # pomijaj podróże dłuższe niż 22 h
# --------------------------

URL = 'https://mcp.kiwi.com'
PLIK = pathlib.Path(__file__).parent / 'site' / 'data.json'


class Kiwi:
    """Minimalny klient MCP (JSON-RPC po HTTP)."""

    def __init__(self):
        self.sesja, self.nr = None, 0
        self.wyslij('initialize', {'protocolVersion': '2025-03-26', 'capabilities': {},
                                   'clientInfo': {'name': 'loty-la', 'version': '1.0'}})
        self.wyslij('notifications/initialized', None, powiadomienie=True)

    def wyslij(self, metoda, parametry, powiadomienie=False):
        tresc = {'jsonrpc': '2.0', 'method': metoda}
        if parametry is not None:
            tresc['params'] = parametry
        if not powiadomienie:
            self.nr += 1
            tresc['id'] = self.nr
        naglowki = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
                    'User-Agent': 'loty-la/1.0 (+https://github.com/remikwyrostek/loty-la)'}
        if self.sesja:
            naglowki['Mcp-Session-Id'] = self.sesja
        zapytanie = urllib.request.Request(URL, json.dumps(tresc).encode(), naglowki)
        with urllib.request.urlopen(zapytanie, timeout=120) as odp:
            self.sesja = odp.headers.get('Mcp-Session-Id') or self.sesja
            tekst, typ = odp.read().decode(), odp.headers.get('Content-Type', '')
        if powiadomienie:
            return None
        if 'event-stream' in typ:
            wiadomosci = [json.loads(''.join(l[5:].strip() for l in blok.splitlines() if l.startswith('data:')))
                          for blok in tekst.replace('\r\n', '\n').split('\n\n') if 'data:' in blok]
        else:
            wiadomosci = [json.loads(tekst)]
        wynik = next(w for w in wiadomosci if w.get('id') == self.nr)
        if 'error' in wynik:
            raise RuntimeError(wynik['error'])
        return wynik['result']

    def szukaj(self, **parametry):
        wynik = self.wyslij('tools/call', {'name': 'search-flight', 'arguments': parametry})
        if wynik.get('isError'):
            raise RuntimeError(str(wynik.get('content'))[:500])
        dane = wynik.get('structuredContent')
        if not (dane and 'itineraries' in dane):
            dane = json.loads(next(c['text'] for c in wynik['content'] if c['type'] == 'text'))
        return dane


def linia(nazwa):
    for dopisek in (' Polish Airlines', ' Royal Dutch Airlines', ' International Air Lines'):
        nazwa = nazwa.replace(dopisek, '')
    return nazwa


def oferty(dane, osoby, dzis):
    if dane.get('currency') != 'PLN':
        raise RuntimeError(f"Zła waluta: {dane.get('currency')}")
    wynik, byly = [], set()
    for lot in sorted(dane['itineraries'], key=lambda x: x['price']):
        tam, powrot = lot['outbound'], lot['inbound']
        skad, czas = tam['route'][0], tam['durationSeconds']
        dep, ret = tam['departureTime'][:10], powrot['departureTime'][:10]
        air = ', '.join(dict.fromkeys(linia(s['carrierName']) for s in tam['segments'] + powrot['segments']))
        if (dep, ret, air) in byly or czas > MAX_LOT_TAM or powrot['route'][-1] != skad or skad not in MIASTA:
            continue
        byly.add((dep, ret, air))
        via = lambda l: ', '.join(s['toCity'] for s in l['segments'][:-1])
        wynik.append({'src': 'Kiwi', 'from': skad, 'city': MIASTA[skad], 'air': air,
                      'stops': tam['stops'], 'via': via(tam), 'bstops': powrot['stops'], 'bvia': via(powrot),
                      'dep': dep, 'ret': ret, 't1': tam['departureTime'][11:16], 't2': tam['arrivalTime'][11:16],
                      'dur': f'{czas // 3600} h {czas % 3600 // 60} min', 'total': round(lot['price']), 'pax': osoby,
                      'bag': lot['baggage']['cabinBag'] >= osoby, 'url': lot['bookingUrl'], 'seen': dzis})
        if len(wynik) == 6:
            break
    return wynik


def main():
    teraz = T.datetime.now(ZoneInfo('Europe/Warsaw'))
    dzis = teraz.date().isoformat()
    od = max(WYLOT_OD, teraz.date() + T.timedelta(days=1))
    if od > WYLOT_DO:
        print('Termin wylotu minął, nic do zrobienia.')
        return
    stare = json.loads(PLIK.read_text(encoding='utf-8'))
    wspolne = dict(flyTo=CEL, departureDate=od.strftime('%d/%m/%Y'), departureDateTo=WYLOT_DO.strftime('%d/%m/%Y'),
                   nights_in_dst_from=NOCY_OD, nights_in_dst_to=NOCY_DO, currency='PLN', locale='pl', cabinClass='M',
                   allow_self_transfer=False)
    zapytania = [dict(flyFrom=k, adults=2) for k in MIASTA]
    zapytania += [dict(flyFrom='WAW', adults=2, max_sector_stopovers=0),
                  dict(flyFrom='WAW', adults=8), dict(flyFrom='KRK', adults=8)]
    nowe, bledy = [], 0
    for z in zapytania:
        for proba in range(3):
            try:
                o = oferty(Kiwi().szukaj(**wspolne, **z), z['adults'], dzis)
                print(z, len(o), 'ofert', f"od {o[0]['total']} zł" if o else '')
                nowe += o
                break
            except Exception as e:  # jedno nieudane miasto nie zatrzymuje reszty
                print(z, 'błąd:', repr(e)[:300])
                time.sleep(5 * (proba + 1))
        else:
            bledy += 1
        time.sleep(2)
    if not nowe:
        sys.exit('Kiwi nie zwróciło żadnych cen. Zostawiam poprzednie dane.')

    # Oferty spoza Kiwi (wpisane ręcznie z Google Flights) znikają po 5 dniach od sprawdzenia.
    granica = (teraz.date() - T.timedelta(days=5)).isoformat()
    reszta = [o for o in stare['offers'] if o['src'] != 'Kiwi' and o['seen'] >= granica]
    najlepsze = {}
    for o in reszta + nowe:
        klucz = tuple(o[k] for k in ('src', 'from', 'air', 'dep', 'ret', 't1', 'pax'))
        if klucz not in najlepsze or o['total'] < najlepsze[klucz]['total']:
            najlepsze[klucz] = o
    lista = sorted(najlepsze.values(), key=lambda o: o['total'] / o['pax'])
    top = lista[0]
    historia = [h for h in stare['history'] if h['d'] != dzis]
    historia.append({'d': dzis, 'pp': round(top['total'] / top['pax']), 'from': top['from'], 'air': top['air']})
    PLIK.write_text(json.dumps({'updated': teraz.isoformat(timespec='seconds'), 'history': historia, 'offers': lista},
                               ensure_ascii=False, indent=1), encoding='utf-8')
    print(f"{len(lista)} ofert, najtaniej {historia[-1]}, nieudane zapytania: {bledy}")


if __name__ == '__main__':
    main()
