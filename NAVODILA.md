# Kosovnice

Spletna aplikacija za vnos kosovnic iz tehničnih risb, za naročila in za bazo materialov
(namesto VESOLJSKE BAZE in Excelove KOSOVNICE z makri). Teče na vašem strežniku. Uporabniki jo
odprejo v brskalniku, brez nameščanja.

* **ARTIKEL**: kosovnica ene risbe. Vpis ročno ali uvoz iz DWG/DXF/PDF/XLSX/CSV. Korekcija sprejme formulo
  (`=(600x25)+(600*850)`). Iz izbranih pozicij naredi nov artikel `RISBA-POZ-1-2-3`.
* **SKLOPI** (v naročilu): naročilo razdeliš na sklope za proizvodnjo (transporterji, pogon, nakladalnik …). Zavihek **Sklopi**
  na desni: dodaj sklop, dodeli risbe po vzorcu številke (npr. `1561-03-*`) ali v stolpcu Sklop. Seznam lahko filtriraš
  in razvrstiš po sklopih. V **Poraba materiala** izbereš sklope (nič izbrano = celo naročilo) in natisneš ali izvoziš samo njihovo porabo.
  Sklop na kosovnice ne vpliva, zato ga lahko spreminjaš tudi pri potrjenem naročilu.
* **NAROČILO**: seznam artiklov s količinami. Postavke se same povežejo z obstoječimi artikli (po številki
  artikla SAOP, nato po številki risbe). Če artikla ni, nastane prazen artikel. **Potrdi naročilo**
  zamrzne vse kosovnice.
* **MATERIALI**: ima tri dele.
  * Baza materialov.
  * Prepoznavanje: oblike (pločevina, jeklo okroglo, lama … → PL, D, _) in material (besede z risb → pripona IN/H/MN/-BRON in barva).
  * Opozorila.
* **Zavihki:** vsak odprt artikel in naročilo dobi svoj zavihek zgoraj (oznaka = številka risbe ali naročila).
  Med zavihki preklapljaš brez izgube neshranjenih sprememb (● = neshranjeno). × zapre zavihek.
* Izvoz v .xlsx s formulami, ki delujejo v Excelu in LibreOfficu. Listi: KOSOVNICA, ZA ODPIS MATERIALA, OPOZORILA.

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

Brez SQL Serverja aplikacija uporablja datoteko SQLite v mapi `data`. To zadošča za preizkus in za
manjšo ekipo.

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

Geslo za skupne nastavitve (Nastavitve → Sistem) je neobvezno. Če ga pozabite, na strežniku v mapi aplikacije
zaženite **`ponastavi_geslo.bat`** (ali `py -3 server.py --config config.ini --reset-password`). Geslo se izbriše,
vsi podatki ostanejo, aplikacije ni treba ustaviti. Novo geslo nato nastavite v aplikaciji.

### Varnostne kopije

* **SQL Server**: bazo `Kosovnice` vključite v obstoječi načrt varnostnega kopiranja.
* **SQLite**: kopirajte `data\kosovnice.sqlite`. Kopijo lahko prenesete tudi v aplikaciji (meni z vašim imenom → prenesi varnostno kopijo).

## 3. Uporabniki

Prijave ni. Vsak ob prvem obisku vpiše svoje ime (gumb desno zgoraj). Ime se zapiše v zgodovino
sprememb. Aplikacija je namenjena notranji mreži, zato je ne izpostavljajte internetu.

V istem meniju nastavite **najvišji IDENT, ki je že v SAOP**. Gumb »Predlagaj« pri novem materialu
predlaga naslednjo prosto številko nad to mejo.

## 3a. Nastavitve (meni KOSOVNICE levo zgoraj)

* Nastavitve odpreš v meniju pod logotipom KOSOVNICE (levo zgoraj).
* **Osebno** (samo na tvojem računalniku): ime, svetla / temna tema, gostota vrstic, velikost pisave, stolpci v Porabi materiala (Neto, Bruto, Za nabavo, Kupiti, Zaloga …),
  stolpec IDENT, začetni zavihek in **izvoz** (.xlsx / .ods / .csv, kateri listi, žive formule ali samo vrednosti,
  barve, datum v imenu datoteke). Izvoz .ods deluje samo, če je na strežniku nameščen LibreOffice.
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
* **Zaloga SAOP**: pripravljeno za kasneje.
* **Sistem**: najvišji IDENT v SAOP, geslo za skupne nastavitve in Prepoznavanje, profili uvoza, varnostna kopija.

## 4. Uvoz risb – kako deluje

1. **Uvoz ▾** → spustite datoteko (ali prilepite tabelo iz Excela).
2. Aplikacija poišče glavo tabele (POZ, NAZIV, MATERIAL, KOS, mere …). Če stolpcev ne prepozna, jih
   določite sami. Nastavitev se zapomni za naslednjo risbo z enako glavo.
3. Naziv in material z risbe se prevedeta v naziv iz baze po dveh tabelah v **MATERIALI → Prepoznavanje**.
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

**Tiskanje risb (Inventor A4/A3):** v NAROČILU označi postavke (ali v zavihku Sklopi sklope) in klikni **Tiskaj risbe**. Program
poišče mapo naročila (Nastavitve → Tiskanje → Risbe naročila: mapa z naročili; ime podmape se začne s številko naročila) in v njej
RISBE; datoteka spada k risbi, če se ime začne s številko risbe (več datotek → izbereš). Pokaže, kaj se natisne in kaj se preskoči
(ni datoteke, ni Inventor, format, ki ni vklopljen). Risbe nariše strežnik (DWG → DXF z ODA, nato ezdxf; shrani se v data/cache),
zrcaljeni deli (…ZR, npr. 1602-01-08ZR) se natisnejo z osnovno risbo 1602-01-08 – enkrat, tudi če sta v naročilu obe
(če osnovne risbe ni v RISBE, se natisne risba ZR; nastavitev »ZR: natisni osnovno risbo«); natisne se ločeno po formatih – vsak format svoj tisk (A3 ležeče, A4 pokončno …), v merilu 1:1. Potrebuje ODA File Converter in
paket ezdxf (py -3 -m pip install ezdxf).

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

**Dopolnjevanje kosovnice:** če artikel že ima vrstice (npr. iz DXF za laser) in nato uvoziš risbo s kosovnico, je privzeto
»Dopolni po pozicijah«: obstoječe pozicije ostanejo z izračunanimi merami, dodajo se manjkajoče (cevi, profili …), vrsticam brez
materiala se material dopolni. Če se pozicija ne ujema (npr. v kosovnici PL 5 iz DXF, na risbi PL 8 – napačno ime DXF), ali
je v kosovnici pozicija, ki je na risbi ni, je vrstica označena »preveri« z opombo.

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
* Pregled zaloge iz SAOP (okvirno) in seznam »za naročit«.
* Predogled DWG/DXF risbe v zavihku Risba.
* Uvoz STEP.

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
