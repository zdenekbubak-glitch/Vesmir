# Výzkumné štítky zpráv KN

Detail české zprávy může pod titulkem ukázat jeden výzkumný štítek. Rozhoduje hlavní výsledek české zprávy a opora v primárním zdroji.

| Hodnota `research_method` | Štítek | Použití |
| --- | --- | --- |
| `observation` | Měření a pozorování | Autoři pořídili vlastní měření nebo pozorování pro danou práci. |
| `data_analysis` | Analýza dat | Empirický výsledek vychází výhradně z dříve pořízených pozorování. |
| `modeling` | Modelování | Výsledek vychází ze simulace, teoretického modelu nebo jeho předpovědi. |
| `method_instrument` | Metoda a přístroj | Hlavním přínosem je návrh nebo ověření metody, přístroje či mise. |

Hodnota `lecture` ve stejném poli zobrazí štítek **Přednáška**. Editor ji ručně potvrzuje u odborné přednášky nebo přednáškových poznámek. Výukové simulace samy nepředstavují původní výzkumný výsledek. Běžný přehledový článek štítek nedostává. Soukromý automatický návrh tuto hodnotu nepřijímá.

Veřejný denní běh na GitHub Actions štítky nepřiděluje. GitHub ani Pages neposkytují v současném nasazení schválenou neveřejnou schránku pro redakční návrhy. Pages sestavuje a odesílá pracovní strom, takže návrh nesmí být v žádném souboru repozitáře. Výchozí způsob předání je redakční kontrola primárního zdroje po běžném vydání.

Při případném samostatně schváleném denním běhu na důvěryhodném počítači může Editor použít předem vytvořený adresář ve svém lokálním profilu pod `%LOCALAPPDATA%\KN-redakce` a nastavit jeho absolutní cestu v `KN_PRIVATE_RESEARCH_OUTBOX`. Adresář musí ležet mimo checkout a výstupní adresář a přístup do něj má mít jen redakce. Běh tu předá nejvýš jeden soubor na ID článku s klíči `article_id`, `source_url`, `method` a `evidence`. Při chybějící nebo neplatné schránce skript návrh nežádá. Na GitHub Actions a v CI je tato cesta vypnutá i s nastavenou proměnnou. Nevkládejte schránku ani její obsah do GitHub logů, artefaktů ani veřejných dat. Přístup do soukromé schránky v produkčním běhu vyžaduje samostatně dohodnutý způsob předání.

V soukromém běhu je návrh součástí stávajícího překladu jen u nové zprávy s primárním abstraktem z arXiv. Vyžaduje jednu povolenou hodnotu a doslovný souvislý úryvek abstraktu. Shoda úryvku s abstraktem umožňuje rychlou redakční kontrolu. Použitelnost zvolené kategorie posuzuje Editor podle primárního zdroje. Článek se ukládá bez návrhu a může být vydán bez štítku. Automatický návrh nikdy nenastavuje veřejné `research_method`.

## Redakční oprava

V `data/news.json` najdi záznam podle ID a teprve po ověření primárního zdroje nastav `research_method` na jedinou povolenou hodnotu nebo pole odeber při nejasnosti. Do veřejného záznamu dej jen potvrzenou hodnotu. Zachovej ID a `permalink_title`, pokud je uveden. Při dalším denním běhu zůstává potvrzení i odstranění štítku zachováno. U ještě nevydaného článku čekajícího na obrázek je záznam ve `.github/daily-images-pending.json`.

Pro údaj o stavu práce přidej `publication_status` (`preprint` nebo `peer_reviewed`) a `publication_status_source` s konkrétní ověřenou adresou HTTPS. Dokladem může být verze označená jako preprint nebo stránka recenzované práce v časopise. Při nejistotě obě hodnoty vynech. Stav práce se automaticky neurčuje, nezávisí na metodě a nelze ho odvodit jen z názvu zdroje `arXiv` či `RSS`.

## Ověření a návrat

Před rozhodnutím o nasazení spusť offline testy z kořene repozitáře:

```text
python -B -m unittest discover -s scripts -p test_daily_research_labels.py
python -B -m unittest discover -s scripts -p test_daily_pipeline.py
python -B -m unittest discover -s scripts -p test_facebook_daily_text.py
```

Oba generátory sestav v izolované kopii. U známých příkladů ověř jeden správný štítek, samostatný stav práce, chybějící hodnotu, prokliky a mobil i počítač. Nasazení vyžaduje kladnou nezávislou kontrolu zvoleného commitu.

Po případném nasazení nejdřív ověř běžný Pages deploy a nedotčené detailní stránky archivu. Po prvním plánovaném denním běhu ověř nové články bez štítku, nepřítomnost interních polí ve veřejném JSON a zachování běžné distribuce. Po první schválené redakční úpravě zkontroluj správnou kategorii na živém detailu a její zachování po dalším běhu. Produkční denní workflow kvůli ověření nespouštěj ručně.

Při závažné regresi vrať na aktuálním `main` pouze změny vykreslení a denního přidělování pomocí reverzního commitu. Před odesláním znovu sestav izolovanou kopii. Nově publikované články a uložená data ponech. Předchozí generátor volitelná pole ignoruje. Ověř běžný Pages deploy a původní zobrazení živého detailu. Denní publikaci na sítě kvůli návratu neopakuj.
