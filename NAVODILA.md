# Kosovnice

Spletna aplikacija za vnos kosovnic iz tehničnih risb, za naročila in za bazo materialov
(namesto VESOLJSKE BAZE in Excelove KOSOVNICE z makri). Teče na vašem strežniku. Uporabniki jo
odprejo v brskalniku, brez nameščanja.

* **Domov** (hiška zgoraj levo): začetni zaslon – levo nov / obstoječi artikel, desno novo / obstoječe naročilo.
  Seznam naročil razvrstiš po **zadnji spremembi** ali po **številki** (↓ najnovejše / ↑ najstarejše; N25-0869 =
  leto 25, naročilo 869 – najprej leto, nato številka). Z **bucikico** desno v vrstici naročilo pripneš na vrh
  seznama (velja za ta računalnik).
* **Kdo in kdaj:** pri vsakem artiklu in naročilu (v seznamih na začetnem zaslonu in desno nad poljem Naziv v
  urejevalniku) piše, kdo ga je ustvaril in kdo ga je zadnji shranil, z datumom. Celotna zgodovina sprememb je v
  zavihku Uporaba in zgodovina / Zgodovina.
* **Artikli in naročila – iskanje** (meni KOSOVNICE): levo pogoji, desno tabela artiklov in tabela naročil.
  Pogoji: artikel (SAOP), številka risbe, naziv, naročilo ali kupec, **material** (ime, IDENT ali skupina, npr. `PL 5`,
  `IDENT 00029` ali `00029`, `INOX`; cele besede in števila – `PL 5` najde PL 5 in PL 5 IN, ne pa PL 25 ali PL 10 ST52,
  `PL5` je isto kot `PL 5`), datum nastanka / spremembe (**pred** / **na** / **po** izbranem dnevu) ter kdo je ustvaril /
  spremenil. Vsi vpisani pogoji veljajo hkrati. Pogoji za artikel omejijo tudi naročila (naročila s temi artikli,
  tudi kot del večjega artikla), pogoj za naročilo pa artikle (artikli v teh naročilih s podsestavi). Pri iskanju
  po materialu stolpec Material pokaže pozicije ali »prek …«, če je material v podsestavu.
  Klik na naslov stolpca razvrsti tabelo (ponovni klik obrne vrstni red); naročila po številki se razvrstijo po
  letu in nato številki. Klik na vrstico odpre artikel ali naročilo. Pripeta naročila so vedno na vrhu.
  **Brisanje artiklov:** v tabeli artiklov jih označi s kljukico (kljukica v glavi = vsi prikazani) in klikni
  **Izbriši izbrane**. Artikel, ki je uporabljen v naročilu ali v artiklu, ki ni izbran, ostane – sporočilo pove,
  kje je uporabljen. Podsestav, ki je izbran skupaj s svojim artiklom, se izbriše.
  **Potrditev brisanja:** pred vsakim brisanjem (naročila, artikla, izbranih artiklov, sklopa) program odpre svoje
  okno z vprašanjem in pove, kaj bo izbrisano. Rdeči gumb izbriše; **Prekliči**, tipka Esc ali klik ob oknu
  ne naredi ničesar. Enter v tem oknu pomeni Prekliči, da se nič ne izbriše po pomoti.
  Z gumbom **Stolpci ▾** desno nad tabelo izbereš, kateri stolpci so vidni (številka risbe / naročila ostane
  vedno); izbira se zapomni na tem računalniku.
* **Meni KOSOVNICE** (klik na logotip): Artikli in naročila (iskanje), Materiali (številka = opozorila v bazi
  materialov), Nastavitve, Tiskanje (natisne artikel ali naročilo v odprtem zavihku), Administracija (uporabniki;
  samo skrbniki), O programu.
* **ARTIKEL**: kosovnica ene risbe. Vpis ročno ali uvoz iz DWG/DXF/PDF/XLSX/CSV. Korekcija sprejme formulo
  (`=(600x25)+(600*850)`); je material, ki se odvzame, zato ne more biti negativna (pri uvozu se minus odstrani in
  vrstica označi »preveri«). Iz izbranih pozicij naredi nov artikel `RISBA-POZ-1-2-3`.
* **SKLOPI** (v naročilu): naročilo razdeliš na sklope za proizvodnjo (transporterji, pogon, nakladalnik …). Zavihek **Sklopi**
  na desni: dodaj sklop, dodeli risbe po vzorcu številke (npr. `1561-03-*`) ali v stolpcu Sklop. Seznam lahko filtriraš
  in razvrstiš po sklopih. V **Poraba materiala** izbereš sklope (nič izbrano = celo naročilo) in natisneš ali izvoziš samo njihovo porabo.
  Sklop na kosovnice ne vpliva, zato ga lahko spreminjaš tudi pri potrjenem naročilu.
  **Predlagani sklopi**: sklope, ki se ponavljajo med naročili in stroji, vpišeš v Nastavitve → Profili podjetij
  (skupni za vse kupce – shrani jih skrbnik) ali pri podjetju (Uredi → Naročila – samo za naročila tega kupca).
  Vsak v svoji vrstici; za **=** lahko dodaš, katere postavke spadajo vanj, ločeno s **;** – vzorec številke risbe
  z `*` ali besede iz naziva ali opombe postavke, npr. `POGON = 1561-03-*; ET-2`. Naročilo jih ponudi v stolpcu
  Sklop (skupina »Predlagani«) in na zavihku Sklopi: klik na predlog doda sklop in vanj postavke brez sklopa, ki
  ustrezajo; **Razporedi po predlogih** naredi to za vse predloge, ki imajo postavke. Pri uvozu seznama v naročilo
  je kljukica »razporedi po predlaganih sklopih«. Postavke, ki so že v sklopu, ostanejo, kjer so.
* **PONUDBA**: ponudba pred naročilom – zapis naročila s **številko ponudbe** in brez številke naročila. Na začetnem
  zaslonu **+ Nova ponudba** (pod Novo naročilo) odpre novo ponudbo z že vpisano predlagano številko (oblika v
  Nastavitve → Ponudbe, privzeto `P-2027-01-02_1`: datum in zaporedna številka tisti dan; brez presledkov). V ponudbi
  izračunaš material kot v naročilu; postavka, ki ima samo naziv (ponudba po telefonu ali po skici), dobi začasno
  številko risbe `<ponudba>-01`, `-02` … – artikel preimenuješ, ko pride prava risba, postavka gre zraven.
  V **GNEZDU** projekt poimenuj po številki ponudbe (npr. `P-2027-01-02_1 ELEVATOR`). Ko kupec potrdi, klikni
  **V naročilo** in vpiši številko naročila: ostane isti zapis s postavkami, artikli in sklopi, številka ponudbe pa
  ostane zraven – KOS (in SOVA) ga najdeta po obeh številkah, zato se deli v GNEZDU ne uvažajo ali gnezdijo znova.
  Nazaj v ponudbo naročila ne moreš spremeniti. Naročilnico kupca lahko nato spustiš v **Uvoz ▾**: pokaže, katere
  postavke so že vpisane, katere imajo drugo količino (kljukica »popravi količine«), katere so nove in katerih ni
  na seznamu (uvoz jih ne briše). Ponudbe se ne potrjujejo (zamrznejo) – to je za naročila. Na začetnem zaslonu
  izbereš **Vse / Naročila / Ponudbe**; ponudba ima oznako »ponudba«, naročilo iz ponudbe pa za številko še številko
  ponudbe. SOVA in DETEL ponudb ne vidita (MCP `list_orders` jih izpusti, razen z `include_offers`).
  Če ponudbo preštevilčiš, se njeni začasni artikli preimenujejo z njo (`P-…_1-01` → `P-…_2-01`), razen tistih, ki
  so uporabljeni še kje drugje. Številko ponudbe pri naročilu lahko še popraviš, a KOS prej vpraša: z njo se izgubi
  povezava z GNEZDO projektom, poimenovanim po stari številki. Ko ponudbo **izbrišeš**, gredo z njo tudi njeni začasni
  artikli (če jih ne uporablja nič drugega). V **Materiali → Opozorila** so artikli brez kosovnice, ki so samo v
  ponudbah, v svojem razdelku »Artikli brez kosovnice v ponudbah« – izgubljene ponudbe tako ne polnijo opozoril.
  Agent AI najde naročilo tudi po krajši številki (`N27-1` za `N27-0001`) ali po celem imenu projekta iz GNEZDA.
* **NAROČILO**: seznam artiklov s količinami. V glavi so številka, naziv, kupec, **Naročilo kupca** (številka
  njihove naročilnice, npr. 26/0123; po njej se tudi išče) in **Rok dobave** (klik na
  koledarček ali vpiši datum; minuli rok je rdeč – tudi v seznamu naročil v Iskanju, kjer se da po roku razvrstiti;
  rok je tudi na izpisu). Postavke se same povežejo z obstoječimi artikli (po številki
  artikla SAOP, nato po številki risbe). Če artikla ni, nastane prazen artikel. **Potrdi naročilo**
  zamrzne vse kosovnice. **Številka artikla** (SAOP), vpisana v naročilu, se ob shranjevanju vpiše tudi v artikel,
  če ta še nima številke. Če jo že ima, ostane njegova (sporočilo pove, katera); številke, ki jo ima drug artikel,
  naročilo ne sprejme. »uredi →« pri neshranjenem naročilu najprej shrani, nato odpre artikel.
  Če v artiklu spremeniš **številko risbe**, naziv ali številko artikla, se sprememba pokaže tudi v vseh
  nepotrjenih naročilih s tem artiklom (naziv ali številka, ki je v naročilu vpisana drugače, ostane). Potrjeno
  naročilo ostane, kot je bilo potrjeno. Preimenovanje se zapiše v zgodovino naročila.
  **Stara KOSOVNICA cele naprave v naročilo** (Uvoz ▾): risbe, ki so v naročilu že vpisane brez kosovnice, dobijo
  kosovnico iz datoteke (številka artikla in količina v naročilu ostaneta; drugačna količina v datoteki se izpiše).
  Risbe, ki jih v naročilu še ni, se dodajo. Artikli, ki že imajo kosovnico, se samo povežejo – razen če pri uvozu
  izklopiš »obstoječe risbe samo poveži«, takrat se njihova kosovnica zamenja. Neshranjen seznam se pred uvozom shrani.
* **MATERIALI** (meni KOSOVNICE → Materiali): ima tri dele.
  * Baza materialov.
  * Prepoznavanje: oblike (pločevina, jeklo okroglo, lama … → PL, D, _) in material (besede z risb → pripona IN/H/MN/-BRON in barva).
  * Opozorila.
* **Zavihki:** vsak odprt artikel in naročilo dobi svoj zavihek zgoraj desno od hiške (oznaka = številka risbe ali naročila).
  Med zavihki preklapljaš brez izgube neshranjenih sprememb (● = neshranjeno). × zapre zavihek.
* Izvoz v .xlsx v obliki stare Excelove KOSOVNICE: isti stolpci (POZ., ST.RISBE, IDENT, KOS/IZD., …, MASA (neto),
  ŽAGA … STRUŽENJE, KOREKCIJA, bruto in izmet v T–V) in iste formule (VLOOKUP v bazo, SUMIF na listu ZA ODPIS
  MATERIALA). Baza, ki jo berejo formule, je skriti list `List1` v isti datoteki
  (namesto povezave na VESOLJSKO BAZO), zato datoteka deluje tudi brez dostopa do strežnika. Edina razlika: pri
  materialih s pravilom »cela tabla« (vibro mreže) je bruto formula aplikacijina. Lista: ZA ODPIS MATERIALA in
  KOSOVNICA (+ skriti List1 z bazo). Natisnjene strani aplikacije ostanejo nespremenjene.

V bazo SAOP aplikacija **ne piše**. Ima svojo bazo.

---

## 1. Kaj potrebujete

| | |
|---|---|
| Python 3.10 ali novejši | https://www.python.org/downloads/windows/. Ob namestitvi obkljukajte »Add python.exe to PATH«. |
| Paketi | `py -3 -m pip install -r requirements.txt`, za SQL Server še `py -3 -m pip install -r requirements-sqlserver.txt` |
| SQL Server (priporočeno) | Obstoječi strežnik je v redu. IT ustvari **prazno bazo** (npr. `Kosovnice`) in prijavo z db_owner samo na tej bazi. |
| ODBC Driver 18 for SQL Server | Microsoftov gonilnik. Na strežniku s SQL Serverjem je pogosto že nameščen. |
| ODA File Converter (neobvezno) | Brezplačen. Potreben je samo za uvoz **DWG**. Namesti ga v privzeto mapo – aplikacija ga najde sama (po namestitvi jo ponovno zaženi). DXF, PDF in preglednice delujejo brez njega. |
| CADCraft (samo strežnik) | Brezplačen (MIT/Apache). Odpre DWG za **pogon SRAKA** ([github.com/M0ti0n/SRAKA](https://github.com/M0ti0n/SRAKA)), ki je vgrajen v KOS. Kosovnico z risbe KOS prebere na dva načina – kot doslej (DWG z ODA, DXF neposredno) in s pogonom SRAKA, ki Inventorjeve poglede in objekte razstavi – in uporabi boljšega. Na Ubuntu strežniku ga namesti `update.sh` sam (`/opt/cadcraft`); Windows: config.ini `[dwg] cadcraft = pot do cadcraft-cli.exe`. DXF za pogon SRAKA CADCrafta ne potrebuje. |

Brez SQL Serverja aplikacija uporablja datoteko SQLite v mapi `data`. To zadošča za preizkus in za
manjšo ekipo.

**Ubuntu strežnik s PostgreSQL:** Kosovnice tečejo tudi na Linuxu, s svojo bazo v PostgreSQL (`[db] postgres = …`).
Namestitev z enim ukazom, storitev, nočne kopije in prenos podatkov s testnega računalnika:
**[deploy/ubuntu/README.md](deploy/ubuntu/README.md)**.

## 2. Namestitev (Windows strežnik)

1. Razpakirajte mapo, npr. v `C:\Kosovnice`.
2. Odprite ukazno vrstico v tej mapi in poženite:
   ```
   py -3 -m pip install -r requirements.txt
   py -3 -m pip install -r requirements-sqlserver.txt      (samo za SQL Server)
   copy config.example.ini config.ini
   ```
3. V `config.ini` vpišite povezavo do SQL Serverja (`[db] mssql = ...`), ali vrstico pustite prazno za SQLite.
   Vrata nastavite v `[server] port` (privzeto 8080).
4. Preizkus: `start.bat`. Nato v brskalniku odprite `http://IME-STREŽNIKA:8080`.
   Ob prvem zagonu se tabele ustvarijo same in baza materialov se napolni (3731 materialov iz VESOLJSKE BAZE).
5. V požarnem zidu Windows dovolite dohodna vrata 8080 (samo za notranjo mrežo).

### Dostop z delovnih računalnikov

Aplikacija se odpre v brskalniku na naslovu `http://IME-STREŽNIKA:8080`. Na računalnike ni treba nič nameščati.

Ikona na namizju (izberi eno):
* **Kot aplikacija (priporočeno):** v Chromu ali Edgu odpri naslov, nato v meniju ⋮ izberi
  *Shrani in deli → Ustvari bližnjico… → »Odpri kot okno«* (Chrome) oziroma
  *Aplikacije → Namesti to spletno mesto kot aplikacijo* (Edge). Dobiš ikono na namizju in v Start meniju,
  aplikacija se odpre v svojem oknu brez zavihkov.
* **Navadna bližnjica:** v datoteki `tools\Kosovnice.url` zamenjaj `STREZNIK` z imenom strežnika in jo kopiraj na namizja.
  IT jo lahko razdeli vsem s skupinskim pravilnikom (GPO).

Lepši naslov: IT lahko v DNS doda ime (npr. `kosovnice`) in v `config.ini` nastavi `port = 80`.
Potem je naslov kar `http://kosovnice`.

### Trajno delovanje kot Windows storitev

Najlažje je z brezplačnim [NSSM](https://nssm.cc/download):

```
nssm install Kosovnice "C:\Program Files\Python312\python.exe" "C:\Kosovnice\server.py --config C:\Kosovnice\config.ini"
nssm set Kosovnice AppDirectory C:\Kosovnice
nssm start Kosovnice
```

Storitev se zažene ob vsakem zagonu strežnika.

### Pozabljeno geslo

Če skrbnik pozabi geslo, na strežniku v mapi aplikacije zaženite **`ponastavi_geslo.bat`** (ali
`py -3 server.py --config config.ini --reset-password`). Vsem skrbnikom se geslo odstrani, vsi podatki ostanejo,
aplikacije ni treba ustaviti. Samo enemu uporabniku: `py -3 server.py --config config.ini --reset-password --user Ime`.
Nato se prijavite brez gesla in ga v KOSOVNICE → Administracija nastavite znova.

### Varnostne kopije

* **SQL Server**: bazo `Kosovnice` vključite v obstoječi načrt varnostnega kopiranja.
* **SQLite**: kopirajte `data\kosovnice.sqlite`. Kopijo lahko prenesete tudi v aplikaciji (meni z vašim imenom → prenesi varnostno kopijo).

### Posodobitev programa in nadgradnja baze

Nova različica: ustavite Kosovnice, zamenjajte datoteke programa (mapo `data` z bazo pustite), zaženite znova.
Baza si zapomni svojo različico (O programu → Baza → različica) in se ob zagonu sama nadgradi:

* **SQLite**: pred nadgradnjo se samodejno naredi kopija v `data\backup\kosovnice_vX_pred_vY_….sqlite`
  (hranijo se zadnjih 10 – starejše se brišejo). Vsak korak nadgradnje teče v svoji transakciji; če spodleti,
  se razveljavi, program se ne zažene in baza ostane na prejšnji različici.
* **SQL Server**: program se ne zažene, dokler baze ne nadgradite zavestno: najprej naredite varnostno kopijo
  baze na SQL Serverju, nato program enkrat zaženite z `py server.py --migrate`.
* **Starejši program na novejši bazi** (npr. vrnitev na prejšnjo različico): program se ne zažene, da ne bi
  pokvaril podatkov, ki jih ne pozna. Namestite novejšo različico ali obnovite bazo iz kopije v `data\backup`.
* Novi stolpci in tabele se dodajo brez nadgradnje (starejši program jih preprosto ne uporablja).

Če se Kosovnice ne zaženejo, je razlog izpisan v črnem oknu pod »KOSOVNICE SE NISO ZAGNALE«.

## 3. Uporabniki in prijava (KOSOVNICE → Administracija)

Kosovnice odprejo samo prijavljeni uporabniki – kdor odpre naslov v brskalniku, vidi le okno za prijavo.

* **Prva prijava:** nova (ali starejša) baza dobi uporabnika **Admin** – skrbnika brez gesla. Prijavite se kot Admin,
  v meniju **KOSOVNICE → Administracija** mu nastavite geslo in dodajte ostale uporabnike.
* **Administracija** (vidijo jo samo skrbniki): seznam uporabnikov (ime, skrbnik, geslo, zadnja prijava), dodajanje,
  preimenovanje, nastavitev ali odstranitev gesla, pravica skrbnika in odstranitev uporabnika. Geslo je neobvezno,
  vendar se brez gesla lahko kot ta uporabnik prijavi vsak, ki pozna ime – skrbniki naj imajo geslo vedno (stran
  opozori, če ga nimajo). Zadnjega skrbnika ni mogoče odstraniti ali mu vzeti pravice.
* Sprememba imena, gesla ali pravice uporabnika ga odjavi na vseh računalnikih. Prijava sicer velja 30 dni v tem
  brskalniku in se med uporabo podaljšuje.
* **Ime** prijavljenega uporabnika se zapiše pri artiklih in naročilih (ustvaril / spremenil) in v zgodovino.
  Preimenovanje uporabnika ne spremeni imen, ki so že zapisana.
* **Skupne nastavitve** (Tiskanje, Izračun, Pravila, Zaloga, Prepoznavanje materialov, predloga mape) lahko spreminjajo
  samo skrbniki; ostali jih vidijo. Kosovnice, naročila in materiale urejajo vsi prijavljeni.
* Gumb z imenom desno zgoraj: **lastno geslo** (nastavi, zamenjaj, odstrani) in **odjava**.
* **Zaščita pred ugibanjem gesel:** po 5 napačnih geslih za isto ime (ali 20 z istega računalnika) v 10 minutah
  počaka to ime (računalnik) 5 minut – tudi pravo geslo takrat ne gre skozi. Drugi uporabniki se prijavljajo normalno.
* Prijavo lahko izklopite (samo za preizkus na enem računalniku): v `config.ini` pod `[server]` vpišite `prijava = ne`.
  Takrat vsak sam vpiše ime, skupne nastavitve pa ščiti staro geslo za skupne nastavitve.

Aplikacija je namenjena notranji mreži (navaden http), zato je ne izpostavljajte internetu.

V istem meniju nastavite **najvišji IDENT, ki je že v SAOP**. Gumb »Predlagaj« pri novem materialu
predlaga naslednjo prosto številko nad to mejo.

## 3b. AI dostop (MCP)

AI pomočnik se lahko poveže na Kosovnice in odgovarja na vprašanja o vaših podatkih, npr. »Kaj manjka v N26-0932?«,
»Katera naročila uporabljajo PL 15?«, »Koliko IPE 180 rabimo za 3 stroje N26-0654?«. Povezava uporablja standard
**MCP** (Model Context Protocol), ki ga podpirajo npr. Claude Desktop, Claude Code in številni programi za lokalne modele.

**AI bere.** Na voljo ima 12 orodij: iskanje artiklov in naročil (tudi po materialu), artikel s kosovnico,
naročilo s postavkami, seznam naročil, poraba materiala (artikel ali naročilo, po sklopih, za N kosov), iskanje po bazi
materialov, prepoznavanje imena materiala (kot pri uvozu), seznam stvari za preveriti, **profili podjetij**,
**datoteke v mapi naročila**, **branje risbe ali seznama tako kot uvoz** (predlagane vrstice kosovnice s prepoznanimi
materiali – iz mape naročila ali datoteka, ki jo AI pošlje; shrani se nič, uvozite sami) in **risbe naročila**
(katera datoteka, format, merilo, ali se natisne in zakaj ne). Ničesar ne shrani in ne spremeni, v SAOP pa sploh ne seže.

**Potrjeno naročilo.** Artikel z naročilom (`get_artikel` z `order`) AI, SOVA in DETEL dobijo tak, kot je zamrznjen v
potrjenem naročilu – isto kosovnico, kot jo uporablja izpis naročila, tudi če je bil artikel medtem spremenjen ali
izbrisan (oznaka `frozen`). Z `line` (postavka iz `get_order`) dobijo točno tisto, kar uporablja ta postavka: po
»Prevzemi novo« pri eni postavki je lahko isti artikel v dveh postavkah zamrznjen različno. Nepotrjeno naročilo: današnja
kosovnica. `id` pomeni samo id (ne številke artikla ali naročila z enakimi števkami).

**Tiskanje risb (neobvezno):** če skrbnik obkljuka **AI sme tiskati risbe naročil**, dobi AI še 13. orodje: natisne
risbe naročila na tiskalnike strežnika (format → tiskalnik iz Nastavitve → Tiskanje → Tiskalniki). AI najprej pove,
kaj bi natisnil in kam, in natisne šele, ko potrdite; formati brez tiskalnika ostanejo za brskalnik. Vsak tisk se
zapiše v zgodovino naročila (»AI (MCP) natisnil risbe A3 …«).

**Vklop** (samo skrbnik, potrebna je prijava z uporabniki): KOSOVNICE → Administracija → **AI dostop (MCP)**:
1. Obkljukaj **MCP vklopljen**.
2. Pri **Nov ključ** vpiši, za kaj je (npr. »Claude – Miha«), izberi uporabnika in klikni **Ustvari ključ**.
3. Ključ (`kos_…`) **kopiraj takoj** – prikaže se samo enkrat. AI dela kot ta uporabnik; vsak klic se zapiše v dnevnik
   strežnika (`MCP Miha: get_order …`).
4. Ključ vpiši v AI program:
   * **Claude Desktop** (Settings → Developer → Edit Config): uporabi most `tools\mcp_bridge.py` iz mape Kosovnic
     (na računalniku mora biti Python); Administracija pokaže celoten primer nastavitve z vašim naslovom in ključem.
   * **Program, ki se poveže na naslov** (HTTP): naslov `http://STREŽNIK:8080/mcp`, glava
     `Authorization: Bearer kos_…`.

Ključ je kot geslo: kdor ga ima, lahko bere vse podatke Kosovnic (in tiska risbe, če je to dovoljeno). Za vsak program naredi svoj ključ in ga prekliči
(**Prekliči**), ko ga ne potrebuješ. Izklop »MCP vklopljen« takoj ustavi vse povezave. Pri spletnem AI (npr. Claude)
gredo vprašanja in prebrani podatki k ponudniku; z lokalnim modelom ostane vse v podjetju.

## 3a. Nastavitve (meni KOSOVNICE levo zgoraj)

* Nastavitve odpreš v meniju pod logotipom KOSOVNICE (levo zgoraj).
* **Osebno** (samo na tvojem računalniku): ime, svetla / temna tema, gostota vrstic, velikost pisave, stolpci v Porabi materiala (Neto, Bruto, Za nabavo, Kupiti, Zaloga …),
  stolpec IDENT, začetni zavihek in **izvoz** (.xlsx / .xls / .ods / .csv, kateri listi, žive formule ali samo
  vrednosti, bruto na listu ZA ODPIS iz KOSOVNICE ali iz neto, barve, datum v imenu datoteke). Izvoz .xls (stari
  Excel 97–2003) in .ods deluje samo, če je na strežniku nameščen LibreOffice.
* **Tiskanje** (skupno): logotip, podatki podjetja, papir, stolpci, noga. Gumb **Natisni** v artiklu in naročilu
  ponudi kosovnico, delavniški list (brez mas in IDENT) in porabo materiala. Natisneš ali shraniš kot PDF.
* **Izračun** (skupno): cena zvarjenca, decimalke, zaokroževanje za nabavo (cele palice / table), privzeti izmet.
* **Posebna pravila** (skupno): vsako pravilo vklopiš ali izklopiš s kljukico.
  * *Cela tabla pri mrežah* (privzeto vklopljeno): za pletene mreže MRE (tabla 2000 × 1000 mm) je bruto cela tabla, če kos
    zasede več kot 60 % table. Kos, ki gre na eno tablo, nikoli ne šteje več kot eno tablo. Kategorijo, mero in mejo lahko spremeniš.
  * *Neprepoznan material z risbe → preveri* (privzeto izklopljeno): vrstica, pri kateri materiala z risbe ni bilo mogoče
    prepoznati, ostane oranžna »preveri« namesto tiho navadno jeklo.
* **Ključavnica:** Izračun, Posebna pravila ter masa, izračun in izmet obstoječih materialov so zaklenjeni. Odklene jih namerno dejanje
  (preprost seštevek + Potrdi), ker vplivajo na vse kosovnice. Dodajanje novih materialov ostane prosto.
* **Zaloga SAOP** (skrbnik): Kosovnice preberejo zalogo iz datoteke, ki jo SAOP redno izvaža (CSV ali Excel), in jo
  pokažejo v Poraba materiala (stolpec **Zaloga**, v enoti materiala: m, m² ali kos; rdeče, če je manj, kot je treba –
  namig pove, koliko manjka in kaj je v datoteki). V SAOP Kosovnice ne pišejo.
  1. **Datoteka ali mapa:** pot, kot jo vidi strežnik (npr. `\\streznik\SAOP\zaloga.csv`). Pri mapi se uporabi
     najnovejša datoteka, ki ustreza imenu (npr. `zaloga*.csv`). Račun, pod katerim tečejo Kosovnice, mora imeti dostop.
  2. **Preberi glavo datoteke** pokaže prvih nekaj vrstic in sam izbere stolpce po imenih (Šifra, Zaloga, EM, Skladišče …).
     Preveri jih; obvezna sta **IDENT** in **Količina**. Ločilo, kodiranje in vrstico z naslovi najde sam.
  3. **Enote:** katera imena v datoteki pomenijo kg, m, m², kos. Zaloga v kg se pretvori v m / m² / kos z maso materiala.
  4. **Skladišča:** označi, katera štejejo (nič označeno = vsa).
  5. **Shrani skupne nastavitve**, nato **Preberi zalogo zdaj**. Okvir na vrhu pokaže, iz katere datoteke je zaloga, koliko
     šifer je prebranih in najdenih v bazi materialov, katerih šifer ni v bazi, neznane enote in napake.
  Strežnik datoteko pregleda na **Preveri vsakih** N minut in jo prebere, ko se spremeni (datoteke, ki se še piše, počaka).
  Pokvarjena ali prazna datoteka ne izbriše zaloge – ostane zadnja dobra, z opozorilom. Če je datoteka starejša od
  nastavljene meje, je v glavi stolpca oznaka **stara**. **Odštej potrebe drugih potrjenih naročil** (potrjenih v zadnjih
  N dneh) stolpec preimenuje v **Prosto**: zaloga minus bruto potrebe drugih potrjenih naročil (namig jih našteje).
* **Profili podjetij**: podjetja (ime, kupci v naročilih, pravila branja, tiskanje risb), shranjene oblike tabel, izvoz in uvoz; glej poglavje 4.
* **Sistem**: najvišji IDENT v SAOP, povezava na Administracijo (uporabniki), varnostna kopija.
* **Diagnostični dnevnik** (kot v GNEZDU): Kosovnice zapisujejo, kaj se dogaja na strežniku in v brskalnikih – vsako
  shranjevanje, brisanje, uvoz, potrditev, tiskanje, prijave, klice AI (MCP), vsako napako (s podrobnostmi za strežnik)
  in počasne klice (nad 2 s), s tem kdo, s katerega brskalnika in računalnika. Branje se ne zapisuje, razen če ne uspe.
  Gesla in vsebina datotek niso v dnevniku. En dan je ena datoteka v `data/logs` (na strežniku `/var/lib/kosovnice/logs`),
  hrani se 30 dni in največ 200 MB. **Prijavi težavo**: kratek opis gre v dnevnik kot označen zapis v tistem trenutku;
  nato **Prenesi dnevnik** (danes, 3, 7 ali 30 dni, zip) in ga pošlji. Vklopi ali izklopi ga lahko samo skrbnik
  (brez prijave: z geslom za skupne nastavitve); privzeto je vklopljen. S prijavo dnevnik prenese samo skrbnik
  (v njem je, kaj so delali vsi); pri neuspeli prijavi se zapiše ime le, če tak uporabnik obstaja, sicer »neznano ime«
  (geslo, vpisano v polje za ime, tako ne pride v dnevnik).

### Premikanje po kosovnici s tipkovnico (kot v Excelu)

* **↑ ↓** – celica nad / pod (v istem stolpcu); pod zadnjo vrstico se doda nova. Ko je pod NAZIV odprt seznam
  materialov, ↑ ↓ izbirata v seznamu.
* **← →** – celica levo / desno v isti vrstici. Kar si vpisal, ostane v celici, iz katere greš.
* **F2**, dvoklik ali klik v besedilo – popravljanje besedila: ← → premikata kazalec, na začetku/koncu besedila
  pa v sosednjo celico.
* **Esc** – razveljavi, kar si vpisal v to celico, odkar si vanjo vstopil.
* **Enter / Tab** – naslednja celica (kot prej).

## 4. Uvoz risb – kako deluje

1. **Uvoz ▾** → spustite datoteko (ali prilepite tabelo iz Excela). Meni se odpre s klikom ali če miško
   pridržite na gumbu 2 sekundi (črta na gumbu kaže čas); tak meni se zapre, ko miško umaknete, razen če ste ga
   že uporabili. Če datoteko povlečete na gumb, se meni odpre takoj in datoteko spustite v polje.
2. Datoteka ima lahko največ 5.000 vrstic s podatki (kosovnica ali seznam naročila jih ima nekaj sto); večja se
   zavrne takoj s sporočilom. Aplikacija poišče glavo tabele (POZ, NAZIV, MATERIAL, KOS, mere …). Če stolpcev ne prepozna, jih
   določite sami. Ko uvoz potrdite, se oblika tabele zapomni – tudi če podjetje naslednjič doda ali premakne stolpec.
   Stolpec z debelino (»Debelina«, »Dicke«, »Thickness«) se doda k nazivu: `Blech` + `5` → `Blech 5`.
   Okrogel kos pločevine v nazivu (`Pl. fi180x10`, `Pl. D240x8`, `PL 10 x Ø180`, obroč `Pl. fi200/fi60x5`) se uvozi kot PL debelina z
   zunanjim (in notranjim) premerom. Če je debelina zapisana zadnja ali v sredini (`Pl. 120x58x6`), velja za debelino
   najmanjša številka, kadar je običajna debelina (1, 1,5, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 35, 40, 50).
   Manganovo jeklo (X120Mn12, 50Mn7, Mn 12, mangan …) je vedno MN (npr. PL 8 MN).
   Kosovnica na risbi DXF/DWG: naziv v dveh ali treh vrsticah je ena pozicija; seznam se konča pri glavi risbe (manjša
   pisava ali njene oznake, npr. Kvaliteta, Masa) ali pri drugi glavi tabele.
   **Profili podjetij:** nad stolpci je izbira **Podjetje**. Podjetje se izbere samo – po glavi tabele ali po kupcu naročila
   (pri uvozu v artikel po kupcu naročila, v katerem je risba) – lahko pa ga izberete sami, »— brez profila —« ali
   »+ novo podjetje…«. Podjetje ima svoja pravila: katere vrstice preskoči (npr. `Summe`), pri kateri vrstici se seznam
   konča (npr. `Kaufteile` – nakupni deli pod njo se ne uvozijo), njihove besede za materiale (`Flachstahl = lama`,
   `Bl. = PL`; samo pri uvozu kosovnice) in enoto mer (mm, cm, m). Uredite jih s »uredi« ob izbiri ali v
   **Nastavitve → Profili podjetij**, kjer so tudi vse shranjene oblike tabel (premik k drugemu podjetju, brisanje).
   Za cele zapise, ki jih ni mogoče zamenjati z besedo, je vzorec: vrstica se začne z `re:`, na desni so skupine `\1`, `\2` …,
   npr. `re:^Kotnik enak\. 0*(\d+)x(\d+)x(\d+) = L \1x\1x\2 L=\3` (»Kotnik enak. 030x3x1300« → L 30x30x3, dolžina 1300).
   Napačen vzorec se ne shrani – sporočilo pove zakaj (tudi vzorec, ki bi bil pri dolgem nazivu prepočasen, npr. `(\d+)+`).
   Kupec naročila spada k podjetju po celih besedah imena brez pravne oblike: »STEM d.o.o.« zajame »Stem d.o.o.,
   Ljubljana«, ne pa »SISTEM d.o.o.«; če ustreza več podjetij, velja najdaljše in najbolj enako ime.
   Podjetje ima lahko tudi **lastne nastavitve tiskanja risb** (formati, samo Inventor, končnica zrcaljenega dela, npr.
   `ZR; SP`, število kopij); veljajo za naročila, katerih kupec spada k temu podjetju.
   **Izvozi vse… / Izvozi / Uvozi iz datoteke…** prenese profile (podjetja, pravila, oblike tabel) v datoteko .json
   in iz nje – npr. iz Kosovnic na računalniku na strežnik. Pri uvozu podjetja, ki že obstaja, izberete
   »Zamenjaj obstoječe« (pravila iz datoteke) ali »Dodaj samo novo« (vaša ostanejo, dodajo se manjkajoče oblike tabel).
   Pokvarjeni ali prepočasni vzorci iz datoteke se izpustijo (vprašanje pred uvozom jih našteje).
   **Naročilnica kupca v PDF** (uvoz v NAROČILO): prebere pozicije – številko risbe, naziv, količino, drugo vrstico pod
   nazivom (npr. ime stroja) – tudi naročilnico z eno samo pozicijo in vrstice pod številko, ki niso pozicije (stroškovno
   mesto). Podjetje najde po imenu v glavi dokumenta, če ga ne izbere kupec naročila. Nad postavkami je okvir
   **Iz naročilnice**: njihova številka naročila, rok dobave in kupec – odkljukana so polja, ki so v naročilu še prazna,
   in se ob »Dodaj postavke« vpišejo. Če imajo postavke različne roke, je rok naročila najzgodnejši, drugačni so v
   opombi postavke. Risba, ki je v naročilnici večkrat, dobi opozorilo. Pri podjetju (Profili podjetij → Naročila)
   izberete, kam gre **druga vrstica pod nazivom**: v opombo, k nazivu ali v sklop.
   Podjetje ustvari in ureja vsak uporabnik; **izbriše** ga in pri uvozu **zamenja obstoječa** podjetja samo skrbnik
   (brez prijave: z geslom za skupne nastavitve, če je nastavljeno).
3. Naziv in material z risbe se prevedeta v naziv iz baze po dveh tabelah v **meni KOSOVNICE → Materiali → Prepoznavanje**.
   V obe lahko dodajate svoje besede.
   * **Oblike** prevedejo naziv: `pločevina 8` → `PL 8`, `jeklo okroglo 40` → `D 40`, `lama 50x8` → `_50x8`, `RHS 80x40x4` → `CEV P 80x40x4`.
   * **Material** doda pripono: `PL 10` + `Hardox 450` → `PL 10 H`.
4. V »Pregled uvoza« vsako vrstico potrdite ali popravite. Rdeče = ni v bazi (»+ dodaj«), oranžno = izberi.

**DXF pozicij za laser:** v ARTIKEL → Uvoz izberi ali povleci vse DXF datoteke pozicij naenkrat. Ime datoteke mora biti
`RISBA_P1_3KOS` (ločilo `_`, `-` ali presledek; razdeljena pozicija `P1A`, `P1B`). Program izračuna točno površino zunanje
konture (črte, loki, polilinije, krogi, spline) in jo vpiše k poziciji: dolžina × širina očrtanega pravokotnika, korekcija =
pravokotnik − površina. Gravure (odprte črte) ne vplivajo. Zaprte konture znotraj obrisa (luknje, okna) se odštejejo – koliko (privzeto 100 %
njihove površine) nastaviš v Nastavitve → Posebna pravila → Luknje in okna v DXF pozicijah.

Debelina: DXF pozicij ima v imenu ni, zato jo program vzame iz imena **mape** (»5 mm«, »PL 5«, »INOX 3« – INOX/Hardox … določi
tudi material). Povleci cele mape ali klikni »izberi mapo…«. V pregledu jo lahko vpišeš za vse ali za vsako vrstico posebej;
nove vrstice dobijo material PL debelina (npr. PL 5, PL 3 IN). Če se debelina razlikuje od kosovnice, te opozori – s kljukico
»zamenjaj debelino« jo popravi.

**DXF za celo naročilo:** v NAROČILO → Uvoz povleci zgornjo mapo (npr. `LASER`) ali »izberi mapo…«. Pričakovana zgradba:
`LASER / SKLOP (npr. POGON) / debelina (npr. PL 5) / RISBA_P1_3KOS.dxf`. Program vsaki risbi vpiše površine v njen artikel
(obstoječi se dopolni, manjkajoči se ustvari – delna kosovnica; cevi, profile ipd. dodaš kasneje ročno). Risbe, ki jih ni v
naročilu, doda kot postavke (kos 1 – preveri), razen podsestavov, ki so že v kosovnici drugega artikla. Imena podmap postanejo
SKLOPI naročila. V pregledu klikneš risbo za podrobnosti in izbereš, katere risbe vpišeš.

**Tiskanje risb:** v NAROČILU označi postavke (ali v zavihku Sklopi sklope) in klikni **Tiskaj risbe**. Program
poišče mapo naročila (Nastavitve → Tiskanje → Risbe naročila: mapa z naročili; ime podmape se začne s številko naročila) in v njej
RISBE; datoteka spada k risbi, če se ime začne s številko risbe (več datotek → izbereš). Pokaže, kaj se natisne in kaj se preskoči
(ni datoteke, ni Inventor, format, ki ni vklopljen). Risbe nariše strežnik (DWG → DXF z ODA, nato ezdxf; shrani se v data/cache),
zrcaljeni deli (…ZR, npr. 1602-01-08ZR) se natisnejo z osnovno risbo 1602-01-08 – enkrat, tudi če sta v naročilu obe
(če osnovne risbe ni v RISBE, se natisne risba ZR; nastavitev »ZR: natisni osnovno risbo«); natisne se ločeno po formatih – vsak format svoj tisk (A3 ležeče, A4 pokončno …), v merilu 1:1. Potrebuje ODA File Converter in
paket ezdxf (py -3 -m pip install ezdxf).
Starejše risbe AutoCAD, narisane v modelu (brez lista), se natisnejo po okvirju risbe: okvir so najdaljše vodoravne in
navpične črte, format se prebere iz glave (atribut FORMAT ali besedilo »Format« z A0–A4), sicer iz velikosti okvirja in
običajnih meril. Okvir se prilagodi papirju (5 mm roba za tiskalnik); v stanju piše format in merilo (npr. »A3 1:5«).
Te risbe niso iz Inventorja – natisnejo se, ko je »samo risbe iz Inventorja« izklopljeno (v skupnih nastavitvah ali v
profilu podjetja).
Risbe iz Inventorja z več pogledi na listu: Inventor da vse poglede v modelu na isto mesto in vsakega pokaže v svojem
oknu; program v vsakem oknu nariše samo njegov pogled (tudi ko je nekdo v risbi kasneje risal z AutoCAD-om in so se pogledi
skrili v blok). Znaki Inventorjeve pisave za simbole (AIGDT) se natisnejo kot znaki – Ø, □ … – ne kot črke »n«, »o«
(na strežniku mora biti pisava DejaVu Sans: `sudo apt install fonts-dejavu-core`, namestitev in posodobitev jo dodata
sami). Listi risbe se natisnejo v vrstnem redu zavihkov, kot v programu CAD.
**Tiskalniki:** v Nastavitve → Tiskanje → Tiskalniki izberete tiskalnik za vsak format (npr. A4, A3 → fotokopirni stroj,
A2, A1 → ploter). Gumb na strani risb se takrat glasi »Natisni A3 ležeče (2) → KONICA« in pošlje liste naravnost na
tiskalnik, brez okna za tiskanje; gumb 🖶 ob njem natisne v brskalniku kot doslej. Tiskalnike na strežniku doda
`deploy/ubuntu/printers.sh` (navodila za strežnik, poglavje 5a).

**Mape za risbe (A3):** NAROČILO → Sklopi: označi sklope s kljukico in klikni **Tiskaj mape** (brez sklopov: ena mapa za celo
naročilo). Pred tiskanjem opozori, če manjka številka, naziv ali kupec ali če izbrani sklop nima risb – lahko prekličeš ali natisneš
vseeno. Natisne se, kar je na zaslonu (tudi neshranjeno). Na mapi je za vsak sklop: kupec, naziv in številka naročila, ime sklopa in seznam risb sklopa. Predloga je risba DXF/DWG v Nastavitve → Tiskanje → Mapa za
risbe; zaprti pravokotniki v barvah so mesta za podatke (modra kupec, vijolična naziv, rumena številka, zelena sklop, rdeča seznam risb),
ostalo se natisne, kot je narisano. Risba je lahko v poljubnem merilu (npr. A3 v merilu 5:1). Tiska se na A3, celoten list z vogali je
pomanjšan v robove tiskalnika (kot »okno + prilagodi papirju« v AutoCADu) – v oknu za tiskanje izberi A3 in 100 %.

**Zrcaljeni deli (ZR) pri uvozu DXF:** DXF za laser se shranijo pod osnovno risbo s skupno količino (1602-01-08_P1_2KOS = 1 za
1602-01-08 + 1 za 1602-01-08ZR). Pri uvozu mape v NAROČILO, ki ima obe risbi, dobi vsaka kosovnica polovico (kljukica v pregledu);
če je v naročilu samo ZR, gredo datoteke osnovne risbe v kosovnico ZR s polno količino. V ARTIKLU 1602-01-08ZR se sprejmejo datoteke
1602-01-08_…; pri osnovni risbi, ki ima artikel ZR, je kljukica »deli z 2« vklopljena. Ker se poimenovanje razlikuje (1602-01-08ZR_P3, 1602-01-08_P3A/P3B …), se v podrobnostih risbe za vsako datoteko izbere:
»÷2 obema«, »samo osnovna« ali »samo ZR« (privzeto ÷2; pozicija z lastno datoteko ZR → samo osnovna). Liha količina pri ÷2 → opozorilo.
V ARTIKLU je pri vsaki datoteki izbira ÷2 / polno / ne.

**Prazne pozicije:** pri uvozu DXF (artikel ali celo naročilo) kosovnica dobi vse pozicije do zadnje – npr. P14 in P20 →
vrstice 1 … 20; tiste brez DXF imajo samo številko pozicije in oznako »prazno« (kljukica v pregledu uvoza). Shranijo se,
artikel je »preveri« in je pod Opozorila, dokler jih ne izpolniš. Uvoz risbe s kosovnico (»Dopolni po pozicijah«) jih zapolni. Prazne vrstice doda le, če je zadnja pozicija največ 150 (zaščita pred tipkarsko napako, npr. P900).

**Brisanje vrstic** (artikel in naročilo): označi vrstice s kljukico na levi (glava stolpca = vse) in klikni **Izbriši vrstice**
nad tabelo (ali Ctrl+Del). Brez izbire je gumb neaktiven.

**Kopiranje vrstic** (artikel in naročilo): označi vrstice s kljukico in klikni **Kopiraj**, nato v istem ali drugem artiklu
(naročilu) klikni **Prilepi** – vrstice se dodajo na konec in dobijo naslednje proste pozicije (par 3/3a ostane par, npr.
16/16a). Deluje med zavihki Kosovnic in tudi v drugem oknu brskalnika na istem računalniku. Pri naročilu gre sklop zraven
po imenu (če ga v naročilu ni, se ustvari). Iz potrjenega naročila lahko kopiraš, prilepiš pa ne.

**Premikanje vrstic** (artikel): primi ročko (dlan s puščico ↕) na koncu polja Naziv in vrstico povleci gor ali dol (ali Alt+↑/↓). Če so
označene vrstice s kljukico in primeš eno od njih, se premaknejo vse. Ključavnica pri **Poz.** določa, kaj se zgodi s
številkami: **odklenjeno** – vrstica gre skupaj s svojo številko pozicije; **zaklenjeno** (zelena) – številke 1, 2, 3 …
ostanejo na mestu, premakne se samo vsebina (preštevilčenje). Nastavitev si zapomni brskalnik.

Enako deluje v **naročilu** (ročka na koncu polja Naziv, ključavnica pri Poz. – naročilo ima svojo, neodvisno od
artikla). Če je seznam filtriran na en sklop, se premikajo samo prikazane postavke, ostale ostanejo na mestu in obdržijo
številke. V pogledu »Razvrsti po sklopih« se postavke premikajo znotraj svojega sklopa (sklop zamenjaš v stolpcu Sklop).

**Razvrščanje po številki risbe** (naročilo): klik na naslov stolpca **Številka risbe** razvrsti postavke A→Z (▲),
drugi klik Z→A (▼), tretji vrne vrstni red, kot je bil pred prvim klikom (⇅). Številke se primerjajo kot številke
(1561-03-2 pred 1561-03-10). Postavke se res premaknejo (shranjeno, natisnjeno in izvoženo v tem vrstnem redu), zato za
pozicije velja ista ključavnica pri **Poz.**: zaklenjeno – številke 1, 2, 3 … ostanejo na mestu; odklenjeno – vsaka
postavka obdrži svojo. Če je seznam filtriran na sklop, se razvrstijo samo njegove postavke. Postavke brez številke
risbe gredo na konec. Potrjenega naročila ni mogoče razvrščati.
Enako deluje klik na **Poz.** (razvrsti po številki pozicije: 1, 2, 10 …). Tu vsaka postavka vedno obdrži svojo
številko pozicije, ne glede na ključavnico. Tretji klik vrne vrstni red izpred prvega razvrščanja, tudi če si vmes
razvrščal po drugem stolpcu.
Potrjenega naročila ni mogoče preurejati.

**Dopolnjevanje kosovnice:** če artikel že ima vrstice (npr. iz DXF za laser) in nato uvoziš risbo s kosovnico, je privzeto
»Dopolni po pozicijah«: obstoječe pozicije ostanejo z izračunanimi merami, dodajo se manjkajoče (cevi, profili …), vrsticam brez
materiala se material dopolni. Če se pozicija ne ujema (npr. v kosovnici PL 5 iz DXF, na risbi PL 8 – napačno ime DXF), ali
je v kosovnici pozicija, ki je na risbi ni, je vrstica označena »preveri« z opombo.

**Kosovnica z risbe na dva načina:** risbo DWG ali DXF KOS prebere kot doslej (DWG pretvori ODA, DXF bere neposredno)
in še s pogonom SRAKA (naša pretvorba, vgrajena), ki Inventorjeve poglede, bloke in objekte razstavi v navadne črte in
besedila. Uporabi se boljši (najdena tabela, več vrstic; ob enakem SRAKA). V pregledu uvoza je ob imenu datoteke
oznaka **SRAKA**, **ODA** ali **DXF** in kaj je dal drugi način (npr. »na dva načina: SRAKA 11 vrstic · ODA 9 vrstic«);
s klikom **uporabi …** preklopiš na drugega – izbira ostane, tudi ko spremeniš stolpce. Tiskanje risb in DXF za
laser iz DWG ostaneta na ODA.

**Posodobitev CADCrafta (Nastavitve → Sistem, samo skrbnik):** vrstica CADCraft pove, katera različica se uporablja.
**Preveri novo različico** pogleda najnovejšo izdajo na GitHubu; **Posodobi na …** jo prenese (~100 MB), preveri s
kontrolno vsoto iz izdaje (SHA256SUMS.txt) in preizkusi, šele nato jo začne uporabljati. Prejšnje različice ostanejo
(zadnje tri): če po posodobitvi risbe DWG berejo slabše, klikni **uporabi** ob prejšnji. Če je CADCraft določen v
config.ini (`[dwg] cadcraft`), se posodablja tam. Vrstica **ODA File Converter** pokaže nameščeno različico in povezavo
na opendesign.com – ODA posodobi IT ročno (paket zahteva sprejem licence).

**Izbira stolpcev pri uvozu (»Vzemi iz uvoza«):** v pregledu uvoza s kljukicami izbereš, katere stolpce vzameš:
Naziv in material, Kos, Mere, Korekcija, Opomba. Izbira se zapomni na tem računalniku.
* **Dodaj / Zamenjaj** (nova kosovnica): neizbrani stolpci ostanejo prazni (kos = 1); naziv ali material je vedno zraven.
* **Dopolni po pozicijah** (kosovnica že ima vrstice): izbrani stolpci prepišejo isto pozicijo, neizbrani ostanejo, kot
  so; razlika v nazivu ali kosih pri neizbranih je označena »preveri«. Zamenjan material je tudi označen »preveri«
  (opomba »uvoz: prej …«). Kljukica **dodaj nove pozicije** pove, ali se dodajo pozicije, ki jih v kosovnici še ni.
  V pregledu stolpec »V kosovnici« pove za vsako vrstico, kaj se bo zgodilo (npr. »kos 5 → 4«).
* **DXF za laser** (»Vzemi iz DXF«): **mere in korekcijo**, **število kosov iz imena datoteke** in **dodaj nove
  pozicije**. Če številka kosov ni izbrana, se drugačno število v imenu datoteke le označi »preveri«
  (»DXF 5 kos, kosovnica 4 kos«); če nove pozicije niso izbrane, se DXF pozicije, ki je v kosovnici ni, ne doda
  (»ne doda – napačna mapa ali ime?«). Opomba, ki je že v vrstici, ostane – ime DXF se doda zraven.

Primer: najprej uvoziš kosovnico z risbe in odkljukaš Mere in Korekcija (točne pozicije, nazivi, materiali, kosi),
nato DXF istega dela z izbranim samo »mere in korekcijo« – mere pridejo iz DXF, drugo ostane z risbe, napačno
razporejene ali napačno poimenovane datoteke pa so označene. Gre tudi obratno: najprej DXF, nato risba z izbranima
Naziv in material ter Kos.

**Obroč (rondela z luknjo):** v stolpec Dolž. vpiši `D320/D100`.

Staro KOSOVNICO cele naprave (.xls/.xlsx) uvozite v **NAROČILO**. Nastane artikel za vsako risbo in
naročilo s količinami.

## 5a. Uvoz obstoječih Excel kosovnic (množično)

Za prenos vseh starih kosovnic (ena Excel datoteka = en artikel) je orodje `tools\bulk_import.py`.
Za stare .xls datoteke mora biti nameščen paket xlrd (`py -3 -m pip install xlrd`).

```
py -3 tools\bulk_import.py "\\STREŽNIK\Kosovnice"            (preizkus – nič ne zapiše, naredi samo poročilo)
py -3 tools\bulk_import.py "\\STREŽNIK\Kosovnice" --write    (uvoz)
```

* Ime datoteke »BOBEN POGONSKI 1567-52-12, 522674.xls« da naziv, številko risbe in številko artikla SAOP.
* Ena risba → artikel s kosovnico. Samo nekaj pozicij (»…-POZ-1-2-3«) → artikel, povezan z risbo.
  Več risb → artikel iz imena datoteke s podsestavi; vsaka risba postane svoj artikel (enkrat, tudi če je v več datotekah).
* Če se ista risba v dveh datotekah razlikuje, obvelja novejša datoteka (`--keep-first`: prva). Vse je v poročilu.
* Prekinjen uvoz lahko poženeš znova – že uvožene datoteke preskoči. Približno 0,15 s na datoteko (50 000 ≈ 2 uri).
* Poročilo (.csv za Excel) našteje vsako datoteko: OK / opozorilo / napaka in zakaj.

## 5. Kaj še pride

* Izvoz kosovnice v SAOP (XML). Potrebujemo vzorčno XML datoteko iz SAOP.
* AI: predlogi pri uvozu (vrstice »preveri« / »ni v bazi«), ki jih potrdi uporabnik.
* Seznam »za naročit« iz zaloge SAOP (vsa odprta naročila skupaj).
* Predogled DWG/DXF risbe v zavihku Risba.
* Uvoz STEP.

### Pisave

Program ima s seboj pisavo **Barlow** (zasloni) in **Barlow Semi Condensed** (tabele kosovnic in izpisi) v mapi
`static\fonts` – izgled je enak na vseh računalnikih in v PDF-jih, tudi brez interneta. Licenca: SIL Open Font
License 1.1 (`static\fonts\OFL-Barlow.txt`). Datoteke .woff2 so iste kot v programu GNEZDO, zato sta programa
videti enako. Excelovi izvozi ostanejo v pisavi Arial CE (kot stara KOSOVNICA).

## 6. Za IT

* `server.py`: strežnik (samo standardna knjižnica Python + openpyxl). Zažene se z `--config`, `--port` ali `--data`.
* `kos/`: poslovna logika:
  * `db`: SQLite/SQL Server
  * `recog`: prepoznavanje materialov
  * `calc`: izračun mas
  * `repo`: podatki
  * `imports`: branje datotek
  * `xlsx`: izvoz
* `static/`: spletni vmesnik (navaden JavaScript, brez povezave na internet).
* `tools/convert_baza.py`: pretvorba VESOLJSKE BAZE (.xls → CSV), če bi bilo treba bazo uvoziti znova.
* Podpora za SQL Server je napisana, a še ni preizkušena na vašem strežniku. Ob prvem zagonu
  preverite izpis v konzoli. Napake nam pošljite.
