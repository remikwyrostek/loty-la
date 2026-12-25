"""Pobiera ceny lotów Polska -> Los Angeles z Kiwi.com i Google Flights (przez SerpApi) i zapisuje site/data.json."""
import datetime as T, json, os, pathlib, random, sys, time, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

# --- Tu zmienisz podróż ---
CEL = 'LAX'
WYLOT_OD, WYLOT_DO = T.date(2027, 9, 1), T.date(2027, 9, 16)
NOCY_OD, NOCY_DO = 13, 21
MIASTA = {'WAW': 'Warszawa', 'KRK': 'Kraków', 'GDN': 'Gdańsk', 'WRO': 'Wrocław', 'KTW': 'Katowice', 'POZ': 'Poznań'}
MAX_LOT_TAM = 22 * 3600  # pomijaj podróże dłuższe niż 22 h
# Darmowy plan SerpApi to 250 wyszukiwań na miesiąc, więc najwyżej 7 dziennie:
GOOGLE_KONTROLA = 2  # najtańsze znane loty z Google, sprawdzane codziennie
GOOGLE_NOWE = 5      # inne miasta i daty, codziennie inny zestaw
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


PRZESIADKI = {'AMS': 'Amsterdam', 'CDG': 'Paryż', 'LHR': 'Londyn', 'FRA': 'Frankfurt', 'MUC': 'Monachium',
              'ZRH': 'Zurych', 'VIE': 'Wiedeń', 'CPH': 'Kopenhaga', 'HEL': 'Helsinki', 'ARN': 'Sztokholm',
              'OSL': 'Oslo', 'KEF': 'Reykjavik', 'IST': 'Stambuł', 'WAW': 'Warszawa', 'BRU': 'Bruksela',
              'DUB': 'Dublin', 'MAD': 'Madryt', 'LIS': 'Lizbona', 'JFK': 'Nowy Jork', 'EWR': 'Nowy Jork',
              'ORD': 'Chicago', 'DFW': 'Dallas', 'SFO': 'San Francisco', 'SEA': 'Seattle', 'ATL': 'Atlanta',
              'PDX': 'Portland', 'SLC': 'Salt Lake City', 'MSP': 'Minneapolis', 'DTW': 'Detroit', 'BOS': 'Boston',
              'DEN': 'Denver', 'IAH': 'Houston', 'IAD': 'Waszyngton', 'PHL': 'Filadelfia', 'YYZ': 'Toronto'}


def wglad(w, skad, dep, ret, osoby, dzis):
    """Historia cen i widełki typowej ceny według Google, przeliczone na osobę."""
    if not w:
        return None
    zakres = w.get('typical_price_range') or [None, None]
    os_ = lambda x: None if x is None else round(x / osoby)
    dni = {}
    for znacznik, cena in w.get('price_history') or []:
        dni[T.datetime.fromtimestamp(znacznik, ZoneInfo('Europe/Warsaw')).date().isoformat()] = os_(cena)
    return {'from': skad, 'dep': dep, 'ret': ret, 'pax': osoby, 'poziom': w.get('price_level'), 'teraz': os_(w.get('lowest_price')),
            'od': os_(zakres[0]), 'do': os_(zakres[1]), 'hist': sorted(dni.items()), 'seen': dzis}


def google(klucz, skad, dep, ret, osoby, dzis):
    parametry = dict(engine='google_flights', departure_id=skad, arrival_id=CEL, outbound_date=dep, return_date=ret,
                     type=1, travel_class=1, adults=osoby, currency='PLN', hl='pl', gl='pl', deep_search='true',
                     api_key=klucz)
    with urllib.request.urlopen('https://serpapi.com/search.json?' + urllib.parse.urlencode(parametry), timeout=180) as odp:
        dane = json.load(odp)
    if dane.get('error') and 'any results' not in dane['error']:
        raise RuntimeError(dane['error'])
    wynik = []
    loty = [l for l in dane.get('best_flights', []) + dane.get('other_flights', []) if l.get('price')]
    for lot in sorted(loty, key=lambda l: l['price']):
        odcinki, czas = lot['flights'], lot['total_duration']
        air = ', '.join(dict.fromkeys(linia(o['airline']) for o in odcinki))
        if czas * 60 > MAX_LOT_TAM or any(w['air'] == air for w in wynik):
            continue
        # Google podaje tu tylko lot tam; "price" to cena w obie strony dla wszystkich osób.
        wynik.append({'src': 'Google', 'from': skad, 'city': MIASTA[skad], 'air': air, 'stops': len(odcinki) - 1,
                      'via': ', '.join(PRZESIADKI.get(p['id'], p['id']) for p in lot.get('layovers', [])),
                      'dep': dep, 'ret': ret, 't1': odcinki[0]['departure_airport']['time'][-5:],
                      't2': odcinki[-1]['arrival_airport']['time'][-5:], 'dur': f'{czas // 60} h {czas % 60} min',
                      'total': round(lot['price']), 'pax': osoby, 'seen': dzis})
        if len(wynik) == 4:
            break
    return wynik, wglad(dane.get('price_insights') or {}, skad, dep, ret, osoby, dzis)


def ceny_google(klucz, stare, od, dzis):
    """Zwraca aktualne oferty z Google, wglądy w historię cen i informację, czy wszystko padło."""
    grupa = lambda o: (o['from'], o['dep'], o['ret'], o['pax'])
    oferty_g = [o for o in stare if o['src'] == 'Google' and o['dep'] >= od.isoformat()]
    plan = list(dict.fromkeys(grupa(o) for o in sorted(oferty_g, key=lambda o: o['total'] / o['pax'])))[:GOOGLE_KONTROLA]
    miasta = ['KRK', 'WAW', 'GDN'] * 2 + ['WRO', 'KTW', 'POZ']
    daty = [od + T.timedelta(days=i) for i in range((WYLOT_DO - od).days + 1)]
    los = random.Random(dzis)
    while len(plan) < GOOGLE_KONTROLA + GOOGLE_NOWE:
        dep = los.choice(daty)
        ret = dep + T.timedelta(days=los.choice([14, 15, 16, 18, 21]))
        nowe = (los.choice(miasta), dep.isoformat(), ret.isoformat(), 2)
        if nowe not in plan:
            plan.append(nowe)
    bledy, wglady = 0, []
    for g in plan:
        try:
            swieze, w = google(klucz, *g, dzis)
            print('Google', g, len(swieze), 'ofert', f"od {swieze[0]['total']} zł, {swieze[0]['air']}" if swieze else '')
            oferty_g = [o for o in oferty_g if grupa(o) != g] + swieze
            if w:
                wglady.append(w)
                print('   wgląd:', {k: v for k, v in w.items() if k != 'hist'}, len(w['hist']), 'dni historii', w['hist'][:2], w['hist'][-2:])
        except Exception as e:
            bledy += 1
            print('Google', g, 'błąd:', str(e).replace(klucz, '***')[:300])
        time.sleep(1)
    return oferty_g, wglady, bledy == len(plan)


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
        wiek = teraz - T.datetime.fromisoformat(stare['updated'])
        if wiek < T.timedelta(hours=24):
            print('Kiwi nie zwróciło żadnych cen. Zostawiam poprzednie dane, spróbuję za 2 godziny.')
            return
        sys.exit('Kiwi nie zwraca cen od ponad doby. Strona pokazuje stare dane.')

    z_google, google_padl = [o for o in stare['offers'] if o['src'] == 'Google'], False
    wglady = stare.get('wglad', [])
    klucz = os.environ.get('SERPAPI_KEY', '').strip()
    google_dzien = stare.get('google')
    if not klucz:
        print('Brak klucza SERPAPI_KEY, pomijam Google.')
    elif google_dzien == dzis and 'wglad' in stare:
        print('Google już dziś sprawdzone, oszczędzam limit.')
    else:
        z_google, swieze, google_padl = ceny_google(klucz, z_google, od, dzis)
        id_w = lambda w: (w['from'], w['dep'], w['ret'], w['pax'])
        nowe_id = {id_w(w) for w in swieze}
        stare_od = (teraz.date() - T.timedelta(days=14)).isoformat()
        wglady = swieze + [w for w in wglady if id_w(w) not in nowe_id and w['seen'] >= stare_od]
        google_dzien = dzis  # jedna próba dziennie, także po błędzie

    # Oferty z Google znikają po 5 dniach od ostatniego sprawdzenia.
    granica = (teraz.date() - T.timedelta(days=5)).isoformat()
    reszta = [o for o in z_google if o['seen'] >= granica]
    najlepsze = {}
    for o in reszta + nowe:
        id_ = tuple(o[k] for k in ('src', 'from', 'air', 'dep', 'ret', 't1', 'pax'))
        if id_ not in najlepsze or o['total'] < najlepsze[id_]['total']:
            najlepsze[id_] = o
    lista = sorted(najlepsze.values(), key=lambda o: o['total'] / o['pax'])
    top = lista[0]
    historia = [h for h in stare['history'] if h['d'] != dzis]
    wpis = {'d': dzis, 'pp': round(top['total'] / top['pax']), 'from': top['from'], 'air': top['air']}
    wczesniej = [h for h in stare['history'] if h['d'] == dzis and 'min' in h]
    historia.append(min(wczesniej + [wpis | {'min': 1}], key=lambda h: h['pp']))  # najniższa cena dnia
    PLIK.write_text(json.dumps({'updated': teraz.isoformat(timespec='seconds'), 'google': google_dzien, 'wglad': wglady, 'history': historia, 'offers': lista},
                               ensure_ascii=False, indent=1), encoding='utf-8')
    print(f"{len(lista)} ofert, najtaniej {historia[-1]}, nieudane zapytania: {bledy}")
    if google_padl:
        sys.exit('Google Flights (SerpApi) nie odpowiada. Sprawdź klucz i limit na serpapi.com. Ceny z Kiwi zapisane.')


if __name__ == '__main__':
    main()
