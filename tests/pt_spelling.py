"""Spellings that are Spanish (or invented), not Portuguese: shared by test_page.py and test_web.py,
kept here so test_web.py does not need Playwright."""

NOT_PORTUGUESE = (r"ç[eiéíêî]|\b(?:començ\w*|también|usted|habilidad\w*|competencia|ocupaciones|añadir"
                  r"|contenido|aquí)\b")
