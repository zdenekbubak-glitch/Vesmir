# Týdenní obrázek na Facebooku

Pilot má čtyři nedělní příspěvky v 19:15 českého času. V pořadí jde o tranzit planety, pulsar, rotační křivky galaxií a interferenci elektronů. Položky jsou vlastní schémata galerie KN s kreditem a podmínkami CC BY 4.0. Výběr je pevný a odkaz vede ke konkrétnímu schématu. Příspěvek nese vlastní přílohu obrázku v Bufferu a měřený odkaz v textu. Další díla mimo pilot přidejte až po ověření práv u konkrétního díla a podmínek dalšího zveřejnění na Facebooku.

## Náhled a spuštění

Před aktivací spusťte workflow **Týdenní obrázek na Facebooku** s výchozím `publish=false`. V logu se zobrazí čtyři pilotní texty a čtyři lednové náhledy s termíny a odkazy. Lokálně lze spustit `python scripts/weekly_facebook_image.py` a `python -m unittest discover -s scripts -p test_weekly_facebook_image.py`.

Pro aktivaci nastavte repozitářové proměnné `FB_WEEKLY_IMAGE_START` na domluvenou neděli ve formátu `YYYY-MM-DD` a `FB_WEEKLY_IMAGE_ENABLED` na `true`. Používá se existující `BUFFER_API_KEY` z GitHub Actions Secrets. V cron-job.org nastavte na neděli 19:15 zónu `Europe/Prague` a autentizovaný GitHub API požadavek `POST /repos/zdenekbubak-glitch/Vesmir/actions/workflows/weekly-facebook-image.yml/dispatches`, tělo `{"ref":"main","inputs":{"publish":true}}`. Přístupový token uložte výhradně v hlavičce `Authorization: Bearer …` spravované plánovačem. Použijte přístup omezený na toto repo s oprávněním Actions write. Bez schváleného pokračování po pilotu úlohu vypněte. Okno 19:15–21:15 umožňuje zpoždění plánovače. Zmeškaný termín se nepřenáší na jiný den a pilot končí po čtvrtém termínu (27. 12. 2026 při startu 6. 12. 2026).

## Lednová série 2027

Po kontrole textů, cílových odkazů, souborů a práv a po povolení nasazení ověřte poslední prosincový pokus. Neměňte start pilotu (ověřte 2026-12-06). Zkontrolujte FB_WEEKLY_IMAGE_ENABLED=true a teprve po samostatném schválení aktivujte FB_WEEKLY_IMAGE_JAN_2027=true. Bez ní se leden přeskočí. Datum určuje místní čas v Praze, nikoli pořadí úspěšných vydání.

V cron-job.org ověřte jedinou stávající týdenní úlohu, časové pásmo, POST a tělo výše. Pokud má prosincový konec, prodlužte jej do 24. 1. 2027 včetně. Pokud je vypnutá, po schválení ji obnovte před 3. 1. Nevytvářejte souběžnou úlohu ani testovací ostrý požadavek. Očekávané neděle v 19:15 (18:15 UTC) jsou 3., 10., 17. a 24. ledna. Jde o čas spuštění, Buffer může publikovat později.

Po posledním okně 24. 1. ve 21:15 a doběhnutí úlohy vypněte tento týdenní cron a nastavte FB_WEEKLY_IMAGE_JAN_2027=false. Ověřte evidenci a přílohu podle pravidel níže. Ani při ponechání plánovače se 31. 1. ani později nic neodešle. Denní distribuci neměňte.

## Evidence a vyhodnocení

Typ `weekly-image` znamená **Týdenní obrázek**. `utm_content` má unikátní klíč ze stávajícího mechanismu. Rezervace je v `data/social_posts.json` zapsaná před odesláním. Opakované spuštění stejný obrázek znovu neposílá. Pokud po chybě zůstane `attempt_reserved`, prověřte skutečný stav v Bufferu před ručním zásahem. Při odpovědi Bufferu se uloží identifikátor a jeho stav v `buffer_status`. Dokud Buffer nepotvrdí obrazovou přílohu, záznam má stav `attachment_pending`. Při následné kontrole se ověří zveřejnění i příloha. K vydaným počítejte jen záznamy s `attachment_status=confirmed` a stavem `sent`, `published` nebo `posted`.

U každého potvrzeného příspěvku vyhodnoťte příchody se shodným `utm_content` za prvních 72 hodin po vydání. První srovnání udělejte po čtyřech týdnech, až uplyne poslední okno 72 hodin. Srovnávací výchozí stav KN byl 31 příchodů přiřazených osmi potvrzeným příspěvkům na Facebooku. Dalších 43 příchodů nebylo přiřazených k této sadě a do jejího průměru nepatří.
