# Druhé posouzení karty pro X

Původní výběr karty a jeho prahy se nemění. Pokud nevybere žádný článek,
nabídne nanejvýš jedno druhé posouzení: nejvýše umístěný kandidát, kterému
ze všech kontrol nevyšlo pouze riziko přehánění. Pokud byla karta již
vybrána nebo Buffer má z tohoto dne záznam, druhé posouzení se neprovádí.

V první verzi umíme získat primární abstrakt z arXiv nebo z Crossrefu
podle jednoznačné citace v rubrice „Journal Reference“ na ScienceDaily.
URL z mediálního článku se nenavštěvují; na Crossref jde pouze ověřený tvar
DOI, abstrakt musí odpovídat DOI i citovanému názvu. Při jiném či
nedostupném zdroji, nejednoznačné citaci nebo chybějícím abstraktu se
náhradní karta nezveřejní.

Model navrhne samostatný český titulek, text karty a text X. Druhým voláním
bez historie se proti primárnímu abstraktu posoudí i titulek a post
samostatně. Pro pokračování musí věcná opora, totožnost práce a zachování
nejistoty být výslovně potvrzeny, doložené doslovnou citací z abstraktu,
a výsledné riziko přehánění nejvýš 2/5. U hypotéz, simulací a modelů musí
být podmíněnost vidět ve všech třech textech. Neschválený nebo nečitelný
návrh, nedostupný model či neveřejný článek znamenají žádnou náhradní kartu.

Schválený text a vazba článek–karta–post jsou dočasné soubory v runneru,
ne nové záznamy ve veřejném článku. Facebook a Bluesky dál vybírají podle
stávajících pravidel a nedostávají náhradní text. Veřejný JPEG je standardní
denní karta; před odesláním musí odpovídat hashi v manifestu běhu.
Při již zaznamenaném příspěvku v Bufferu nevytvářej druhý. Pokud byl
v Bufferu založen, ale potvrzení se nepodařilo uložit, ověř stav v Bufferu,
neopakuj celý denní běh.

Offline testy:
`python -B -m unittest discover -s scripts -p 'test_x_card_recheck.py'`.
Pro desktop používej stejný aktuální kód z hlavní větve; bez workflow
nebo výslovně předaných cest `KN_X_RECHECK_FILE` a
`KN_X_CARD_MANIFEST` se lokálně nic neodesílá a výběr funguje jako dřív.
