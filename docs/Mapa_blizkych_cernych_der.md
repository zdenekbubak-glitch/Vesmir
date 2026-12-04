# Mapa blízkých černých děr v Mléčné dráze

Mapa představuje výběr šesti blízkých systémů Gaia a samostatný referenční bod Sagittarius A*. Katalog zaznamenává stav podkladů k 4. prosinci 2026. Známé systémy jiných tříd, například izolované kandidáty z mikročočkování, tato verze nepokrývá.

## Zdroje údajů

| Objekt | Hmotnost a vzdálenost | Souřadnice |
| --- | --- | --- |
| Gaia BH1, BH3, BH12, BH21 a BH26 | [Gaia Collaboration, tabulka 1](https://arxiv.org/html/2612.04279v1#S3.T1). Vzdálenost v parsecích je `1000 / opravená paralaxa v mas`. Meze odpovídají převrácení obou mezí paralaxy. Hodnoty hmotnosti jsou pro neviditelnou složku M₂. Starší objev BH1 dokládá [El-Badry a kol.](https://doi.org/10.1093/mnras/stac3140), BH3 [Gaia Collaboration](https://arxiv.org/abs/2404.10486). | Gaia DR4, ICRS v epoše J2017.5. V archivu [ARI](https://gaia.ari.uni-heidelberg.de/singlesource.html) jsou pod ID uvedenými v JSON. Soubor obsahuje i odkazy na ověřovací dotazy TAP. |
| Gaia BH27 | [El-Badry a kol., tabulka 2](https://arxiv.org/html/2612.05617v1#S3.T2) uvádí 129,4 ± 1,3 pc a 8,88 ± 0,26 M☉ ze společného vyhodnocení Gaia a pozemní astrometrie. | ICRS v epoše J2017.5. Archiv DR4 pod ID `4557629495620225792` odpovídá souřadnicím v tabulce v mezích jejího zaokrouhlení. Perioda rotace v tabulce patří bílému trpaslíku. |
| Sagittarius A* | [GRAVITY Collaboration, oddíl 4](https://arxiv.org/html/2112.07478#S4) udává 8 277 ± 9 pc a (4,297 ± 0,012) milionu M☉ se statistickými nejistotami. [EHT](https://arxiv.org/abs/2311.09479) nezávisle pozoroval okolí horizontu. | [Rádiová astrometrie ICRF3](https://arxiv.org/abs/2212.00632), epocha 2015.0. Rektascenze a deklinace jsou převedeny na desetinné stupně a galaktické souřadnice standardní ortogonální maticí ICRS → Galactic. |

## Zobrazení a srovnání

V rovině vedené Sluncem jsou souřadnice `x = d cos b cos l`, `y = d cos b sin l` a výška `z = d sin b`. Výchozí kolmý pohled ukazuje x a y se stejnou stupnicí. Otáčený ortografický pohled zohledňuje i výšku z. Svislé spojnice vyznačují průmět do galaktické roviny. Vzdálenost v kartě je prostorová vzdálenost d, která se může lišit od délky naměřené na mapě. Ve velkém měřítku zůstávají polohy u Slunce ve společné značce. Hvězdný disk je schematický. Jeho přibližný průměr vychází z [údaje NASA](https://science.nasa.gov/exoplanets/what-is-a-light-year/). Grafika je vlastní KN pod [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

U žádné položky není doložený použitelný změřený spin. Ekvivalentní průměr se počítá pro nulový spin jako `D = 4GM/c²`, přibližně 5,91 km/M☉. Pro Sagittarius A* jde přibližně o 25,4 milionu km. [Délka maratonu 42,195 km](https://worldathletics.org/disciplines/road-running/marathon) a [jedna astronomická jednotka podle IAU](https://www.iau.org/static/resolutions/IAU2012_English.pdf) jsou délkové reference na samostatné lineární stupnici. Veřejný mapový symbol používá tři třídy hmotnosti kvůli čitelnosti.

Mapa načítá jen soubor `data/blizke-cerne-diry-2026-12-04.json` ze stejného webu. Publikované hodnoty lze rozšířit novou verzí souboru po ověření primárních podkladů a aktualizaci seznamu pro vypnutý JavaScript. Přístupný seznam a karta fungují nezávisle na dostupnosti grafického kontextu Canvas. Mapa WebGL nevyžaduje.
