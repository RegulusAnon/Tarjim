"""Exemplo de uso como biblioteca Python."""
from tarjim import Settings, Translator

tr = Translator(Settings(beam_size=4))

# 1. Frase curta com detecção automática (pt -> en por padrão)
print(tr.translate("Onde fica a farmácia mais próxima?").text)

# 2. Direção explícita: inglês -> árabe
r = tr.translate("The meeting was moved to Thursday.", target="ar")
print(r.text, f"({r.backend}, {r.seconds}s)")

# 3. Árabe -> português, modo conciso
texto = open("examples/exemplo_ar.txt", encoding="utf-8").read()
print(tr.translate(texto, target="pt", concise=True).text)

# 4. Lote (muito mais rápido que um loop): agrupa por direção
for res in tr.translate_many(["Good morning", "Thank you very much", "See you tomorrow"], target="pt"):
    print(res.text)

# 5. Legendas
from tarjim.subtitles import translate_srt
srt, src, tgt = translate_srt(open("examples/exemplo.srt", encoding="utf-8").read(), tr, target="pt")
print(srt)
