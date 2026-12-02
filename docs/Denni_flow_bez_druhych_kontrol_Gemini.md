# Denní zpracování bez druhých kontrol Gemini

Od úpravy z 2. prosince 2026 zůstává sběr, bodování a výběr článků i prvotní české zpracování se schváleným slovníčkem stejné. `fetch_and_update.py` již po překladu nevolá `ArticleReview`, neprovádí samostatnou modelovou opravu ani její opakovanou kontrolu. Zůstává místní kontrola formátu/češtiny, retry prvotního překladu a anglická záloha při jeho selhání. Dosavadní překladová Issues se nemažou.

`publish_daily_images.py` nepoužívá Gemini ani jiný obrazový generátor. Načítá efektivní katalog včetně redakčních a sdílených aktualizací, respektuje existující přiřazení a vybírá místně dostupný tematický obrázek. Zachovává konkrétní pravidla katalogových náhrad. Při výběru se snaží neopakovat pět posledních zdrojů stejného tématu; malý dostupný výběr opakování dovoluje. Přiřazení tématu není odborným posouzením vhodnosti snímku.

Před vydáním nového nebo čekajícího článku se zcela dekóduje hlavní obrázek i náhled a ověřuje se přítomnost popisku, kreditu, zdroje a podmínek použití. Pokud tematický obrázek chybí nebo je nečitelný, denní běh použije označenou neutrální náhradu se znakem KN. ID článku a důvod uvádí přehled GitHub Actions a pole `daily_image_fallback` v článku. Kontrolor tyto případy přednostně předá Editorovi v den vydání. Editor může nastavit nový platný obrázek v redakční výjimce. Při opravě téhož původního souboru stačí po ověření odstranit `daily_image_fallback` a potvrdit původní přiřazení v redakční výjimce. Výměna nevyžaduje opakované odeslání na sítě.

Pokud chybí i použitelná neutrální náhrada, článek zůstane celý v `.github/daily-images-pending.json` s polem `daily_image_hold_reason`. Další články se mohou vydat. Při následujícím úspěšném zpracování se čekající článek vydá jednou s aktuálním datem vložení. Stávající články ani jejich obrázky se plošně nepřerozdělují.

Slovníčková procedura `glossary_issues.py propose` a schvalování v `glossary-issues.yml` zůstávají zapojené. Návrh pojmů stále spotřebovává Gemini API, což je záměr. Zachované jsou také prvotní překlady popisků galerie. Denní karta se nadále skládá pomocí Pillow bez modelového generování. Samostatné starší nástroje pro modelové prověrky nejsou součástí denní cesty; jejich ruční spuštění není potřeba k publikaci a může spotřebovávat API.

Odborné a jazykové posouzení celých textů, vhodnost a fyzikální význam obrázků a správnost práv zajišťuje po vydání Kontrolor KN. Opravy provádí Editor KN a Kontrolor je znovu ověřuje na webu. To přesouvá odbornou prověrku z období před publikací na následnou kontrolu. Kontrola integrity před publikací zůstává. Sociální publikace, ověřování živého nasazení a IndexNow se nemění. Oprava článku není důvodem opakovat denní workflow a publikaci na sítě.

## Ověření

Offline regresní testy změny:

```text
python -B -m unittest discover -s scripts -p test_daily_pipeline.py
python -B tools/test_article_images.py
python -B tools/test_explainer_links.py
```

Nové testy blokují síť a používají falešné odpovědi pro výběr, prvotní překlad a slovníčkové návrhy. Pokrývají frontu a opakované spuštění, chybějící/poškozené soubory a práva, přednost redakčních výjimek, zachování existujícího obsahu a schválení termínu do slovníčku. Pro úplnou kontrolu sestav oba generátory v izolované kopii a ověř výsledné stránky.

Při přípravě byly doloženy tři starší selhávající případy i na původních nezměněných modulech: očekávání pole `license` v JSON-LD u ilustrací Gemini (`test_image_rights.py`) a zastaralá očekávání výběru karty a signatury Bluesky (`test_daily_article_links.py`). Nejde o nové regrese této úpravy; tyto testy nebyly oslabeny ani související chování změněno. `tools/test_translation_control.py` je živý experiment s placeným Gemini, nikoli offline regresní test, a pro tuto změnu se nepoužívá.
