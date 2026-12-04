# Výzkumné štítky zpráv KN

Detail české zprávy může pod titulkem ukázat jeden výzkumný štítek. Rozhoduje hlavní výsledek české zprávy a opora v primárním zdroji.

| Hodnota `research_method` | Štítek | Použití |
| --- | --- | --- |
| `observation` | Měření a pozorování | Autoři pořídili vlastní měření nebo pozorování pro danou práci. |
| `data_analysis` | Analýza dat | Empirický výsledek vychází výhradně z dříve pořízených pozorování. |
| `modeling` | Modelování | Výsledek vychází ze simulace, teoretického modelu nebo jeho předpovědi. |
| `method_instrument` | Metoda a přístroj | Hlavním přínosem je návrh nebo ověření metody, přístroje či mise. |

Denní skript žádá o návrh jako součást stávajícího překladu jen u nové zprávy s primárním abstraktem z arXiv. Vyžaduje jednu povolenou hodnotu a doslovný souvislý úryvek abstraktu v `research_method_evidence`. Hodnotu mimo seznam, víc hodnot, nedoložený nebo chybějící návrh vynechá. Český text zpracuje běžným způsobem. Formální shoda úryvku s abstraktem umožňuje rychlou kontrolu, věcnou podporu kategorie musí ověřit čtenář zdroje. Překlady zpráv z médií, anglické zálohy a pozdější opravy překladů tímto způsobem štítky nepřidávají.

## Redakční oprava

V `data/news.json` najdi záznam podle ID a nastav `research_method` podle ověřené studie nebo ho odeber při nejasnosti. Starý `research_method_evidence` odstraň nebo nahraď novou oporou z primárního zdroje. Zachovej ID a `permalink_title`, pokud je uveden. Při dalším denním běhu zůstává dříve uložený článek v historii a nová klasifikace se u něj nevolá. U ještě nevydaného článku čekajícího na obrázek je záznam ve `.github/daily-images-pending.json`.

Pro údaj o stavu práce přidej `publication_status` (`preprint` nebo `peer_reviewed`) a `publication_status_source` s konkrétní ověřenou adresou HTTPS. Dokladem může být verze označená jako preprint nebo stránka recenzované práce v časopise. Při nejistotě obě hodnoty vynech. Stav práce se automaticky neurčuje, nezávisí na metodě a nelze ho odvodit jen z názvu zdroje `arXiv` či `RSS`.

## Ověření a návrat

Před rozhodnutím o nasazení spusť offline testy z kořene repozitáře:

```text
python -B -m unittest discover -s scripts -p test_daily_research_labels.py
python -B -m unittest discover -s scripts -p test_daily_pipeline.py
python -B -m unittest discover -s scripts -p test_facebook_daily_text.py
```

Oba generátory sestav v izolované kopii. U známých příkladů ověř jeden správný štítek, samostatný stav práce, chybějící hodnotu, prokliky a mobil i počítač. Nasazení vyžaduje kladnou nezávislou kontrolu zvoleného commitu.

Po případném nasazení nejdřív ověř běžný Pages deploy a nedotčené detailní stránky archivu. Po prvním plánovaném denním běhu porovnej nové ID, odkazy a uložená metadata se zdrojovými abstrakty. Ověř nové detaily na živém webu, položky bez štítku, vhodnost všech prvních návrhů, přítomnost nanejvýš jednoho štítku a zachování běžné distribuce. Produkční denní workflow kvůli ověření nespouštěj ručně.

Při závažné regresi vrať na aktuálním `main` pouze změny vykreslení a denního přidělování pomocí reverzního commitu. Před odesláním znovu sestav izolovanou kopii. Nově publikované články a uložená data ponech. Předchozí generátor volitelná pole ignoruje. Ověř běžný Pages deploy a původní zobrazení živého detailu. Denní publikaci na sítě kvůli návratu neopakuj.
