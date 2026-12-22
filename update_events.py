#!/usr/bin/env python3
"""Coleta eventos de cibersegurança e publica events.json e agenda.ics.

Ordem de confiança: a curadoria (dados/curadoria.json) prevalece sobre as
fontes automáticas, e entre elas vale a ordem da lista FONTES. Se uma fonte
cair ou mudar de formato, os eventos dela são mantidos da última coleta boa.
"""
import hashlib
import html
import json
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import yaml

RAIZ = Path(__file__).resolve().parent
SAIDA = RAIZ / "events.json"
INICIO_ARQUIVO = "2026-01-01"
BRASILIA = timezone(timedelta(hours=-3))
HOJE = datetime.now(BRASILIA).date()
GITHUB = "https://raw.githubusercontent.com"

# ---------------------------------------------------------------- utilidades


def sem_acento(texto):
    texto = str(texto or "").replace("ø", "o").replace("ł", "l").replace("’", "'")
    base = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in base if not unicodedata.combining(c)).lower()


def limpar(texto):
    texto = html.unescape(html.unescape(re.sub(r"<[^>]+>", " ", str(texto or ""))))
    return re.sub(r"\s+", " ", texto).strip()


PAISES = {}
for _p in json.loads((RAIZ / "dados/paises.json").read_text(encoding="utf-8")):
    for _n in [_p["nome"], *_p["sinonimos"]]:
        PAISES[sem_acento(_n)] = _p["nome"]

CIDADES = {
    "Prague": "Praga", "London": "Londres", "Berlin": "Berlim", "Munich": "Munique",
    "Vienna": "Viena", "Rome": "Roma", "Venice": "Veneza", "Milan": "Milão", "Lisbon": "Lisboa",
    "Seville": "Sevilha", "Brussels": "Bruxelas", "Geneva": "Genebra", "Warsaw": "Varsóvia",
    "Krakow": "Cracóvia", "Kraków": "Cracóvia", "Athens": "Atenas", "Copenhagen": "Copenhague",
    "Stockholm": "Estocolmo", "Helsinki": "Helsinque", "Tokyo": "Tóquio", "Seoul": "Seul",
    "Singapore": "Singapura", "Bangkok": "Bangcoc", "New York City": "Nova York",
    "New York": "Nova York", "San Francisco": "São Francisco", "Mexico City": "Cidade do México",
    "Budapest": "Budapeste", "Amsterdam": "Amsterdã", "Edinburgh": "Edimburgo",
    "Barcelona": "Barcelona", "Madrid": "Madri", "Macau": "Macau", "Sao Paulo": "São Paulo",
    "Bucharest": "Bucareste", "Zurich": "Zurique", "Bangalore": "Bangalore", "Sofia": "Sófia",
}
# a CFP Time às vezes traz o código do país errado para estas cidades
CIDADE_PAIS = {"brussels": "Bélgica", "stockholm": "Suécia", "vienna": "Áustria", "berlin": "Alemanha",
               "london": "Reino Unido", "paris": "França", "amsterdam": "Países Baixos", "madrid": "Espanha",
               "lisbon": "Portugal", "prague": "Tchéquia", "tokyo": "Japão", "singapore": "Singapura"}
CIDADE_UF = {
    "sao paulo": "SP", "campinas": "SP", "ribeirao preto": "SP", "rio de janeiro": "RJ",
    "belo horizonte": "MG", "uberlandia": "MG", "vitoria": "ES", "curitiba": "PR",
    "londrina": "PR", "florianopolis": "SC", "joinville": "SC", "blumenau": "SC",
    "porto alegre": "RS", "brasilia": "DF", "goiania": "GO", "cuiaba": "MT",
    "campo grande": "MS", "salvador": "BA", "aracaju": "SE", "maceio": "AL", "recife": "PE",
    "joao pessoa": "PB", "natal": "RN", "fortaleza": "CE", "juazeiro do norte": "CE",
    "teresina": "PI", "sao luis": "MA", "belem": "PA", "macapa": "AP", "manaus": "AM",
    "boa vista": "RR", "porto velho": "RO", "rio branco": "AC", "palmas": "TO",
}
MESES = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
MESES_PT = {m: i for i, m in enumerate(
    "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split(), 1)}

TERMO_SEGURANCA = re.compile(
    r"bsides|cyber|ciber|infosec|appsec|devsecops|owasp|hack(?!athon|ers?mang|town)|"
    r"\bsecur|seguranca|privacy|privacidade|lgpd|\bctf\b|forens|pentest|malware|"
    r"offensive|vulnerab|\w+sec\b|\w*seccon\b|criptogra|osint")
FALSO_POSITIVO = re.compile(r"food secur|social secur|securities|hackathon")


def fala_de_seguranca(texto):
    texto = sem_acento(texto)
    return bool(TERMO_SEGURANCA.search(texto)) and not FALSO_POSITIVO.search(texto)


def pais_pt(nome):
    return PAISES.get(sem_acento(nome).strip(), "")


def separar_local(texto):
    """Quebra 'Denver, CO, USA' ou 'Isla Vista USA' em (cidade, país)."""
    texto = limpar(texto)
    partes = [p.strip() for p in texto.split(",") if p.strip()]
    if not partes:
        return "", ""
    pais = pais_pt(partes[-1])
    if pais:
        return (partes[0] if len(partes) > 1 else pais), pais
    if len(partes) > 1 and pais_pt(partes[0]):  # "Romania, Constanța"
        return partes[-1], pais_pt(partes[0])
    palavras = texto.split()
    for n in (4, 3, 2, 1):
        if len(palavras) > n and pais_pt(" ".join(palavras[-n:])):
            return " ".join(palavras[:-n]).strip(" ,"), pais_pt(" ".join(palavras[-n:]))
    return partes[0], ""


def datas_em_ingles(texto, ano):
    """'June 29 - July 2' -> (2027-06-29, 2027-07-02). None se não der para ler."""
    achados = re.findall(r"([A-Za-z]{3,9})?\.?\s*(\d{1,2})(?!\d)", texto)
    mes, dias = None, []
    for nome, dia in achados:
        mes = MESES.get(nome[:3].lower(), mes) if nome else mes
        if mes:
            dias.append((mes, int(dia)))
    if not dias:
        return None
    try:
        inicio, fim = date(ano, *dias[0]), date(ano, *dias[-1])
    except ValueError:
        return None
    if fim < inicio:
        fim = fim.replace(year=ano + 1)
    return inicio.isoformat(), fim.isoformat()


def data_ms(valor):
    # developers.events grava meia-noite UTC
    return datetime.fromtimestamp(valor / 1000, timezone.utc).date().isoformat()


def categoria(nome, tipo="conferencia"):
    n = sem_acento(nome)
    if tipo == "academico" and "secur" in n:
        n = n.replace("privacy", "")  # "security and privacy" é o nome padrão, não o tema
    regras = [
        (r"\bctf\b|capture the flag", "CTF"),
        (r"bsides", "Comunidade"),
        (r"appsec|owasp|devsecops|supply chain|software", "AppSec"),
        (r"crypt|post-quantum|fhe|\bches\b|\bfse\b|\bpkc\b|\btcc\b", "Criptografia"),
        (r"privac|lgpd|\bdpo|pets\b", "Privacidade"),
        (r"forens|\bdfrws|\bdfc\b", "Forense"),
        (r"\bot\b|\bics|critical|industrial|scada", "Infraestrutura Crítica"),
        (r"ident|\biam\b|keycloak", "IAM & Zero Trust"),
        (r"first|csirt|incident|threat intel|\bsoc\b|vulncon", "CSIRT & Defesa"),
        (r"offensive|hack|0day|pwn|nullcon|troopers|sstic|botconf|reverse|re//", "Ofensiva & Pesquisa"),
        (r"\bgovernance|compliance|risk|governanca", "GRC & Auditoria"),
    ]
    for regra, cat in regras:
        if re.search(regra, n):
            return cat
    return "Pesquisa acadêmica" if tipo == "academico" else "Cibersegurança"


DESCRICAO = {
    "Comunidade": "Conferência comunitária, com palestras técnicas e networking.",
    "AppSec": "Segurança de aplicações e desenvolvimento seguro.",
    "Criptografia": "Pesquisa e aplicação de criptografia.",
    "Privacidade": "Privacidade e proteção de dados.",
    "Forense": "Forense digital e investigação.",
    "Infraestrutura Crítica": "Segurança de ambientes industriais e infraestrutura crítica.",
    "IAM & Zero Trust": "Identidade, autenticação e controle de acesso.",
    "CSIRT & Defesa": "Resposta a incidentes, inteligência de ameaças e defesa.",
    "Ofensiva & Pesquisa": "Pesquisa de vulnerabilidades e segurança ofensiva.",
    "GRC & Auditoria": "Governança, risco e conformidade.",
    "Pesquisa acadêmica": "Conferência acadêmica com artigos revisados por pares.",
    "CTF": "Competição de captura de bandeira.",
    "Cibersegurança": "Conferência de segurança da informação.",
}


def evento(nome, inicio, fim, cidade, pais, url, **extra):
    """Monta um evento no formato publicado, ou None se faltar o essencial."""
    nome, cidade = limpar(nome), limpar(cidade)
    nome = re.sub(r"\s+\d{1,2}\.\s*-\s*\d{1,2}\.\s*[A-Z][a-zä]+ 20\d\d$", "", nome)
    if not (nome and re.fullmatch(r"\d{4}-\d\d-\d\d", inicio or "")):
        return None
    if urlparse(url or "").scheme not in ("http", "https"):
        return None
    fim = fim if fim and fim >= inicio else inicio
    tipo = extra.pop("tipo", "conferencia")
    cidade = re.sub(r",\s*[A-Z]{2,3}$", "", cidade)
    if not (cidade == "London" and pais == "Canadá"):
        cidade = CIDADES.get(cidade, cidade)
    online = extra.pop("online", False)
    if online:
        cidade, pais = "Online", "Online"
    cat = extra.pop("category", None) or categoria(nome, tipo)
    e = {
        "name": nome, "start": inicio, "end": fim, "city": cidade, "country": pais,
        "format": extra.pop("format", None) or ("online" if online else "presencial"),
        "category": cat, "type": tipo, "description": extra.pop("description", None) or DESCRICAO.get(cat, ""),
        "url": url.strip(),
    }
    uf = extra.pop("uf", None) or (CIDADE_UF.get(sem_acento(cidade)) if pais == "Brasil" else None)
    if uf:
        e["uf"] = uf
    e.update({k: v for k, v in extra.items() if v})
    return e


def ler_yaml(url):
    # há arquivos com TAB no meio da linha, que o YAML não aceita
    return yaml.safe_load(baixar(url).replace("\t", " "))


def baixar(url):
    pedido = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; cyber-agenda/2.0)", "Accept": "*/*"})
    with urllib.request.urlopen(pedido, timeout=25) as resposta:
        return resposta.read().decode("utf-8", errors="replace")


# ------------------------------------------------------------------- fontes


def agenda_br():
    dados = json.loads(baixar(f"{GITHUB}/jeffersonbb/eventos-infosec-privacidade-brasil/main/eventos.json"))
    for e in dados["eventos"]:
        cfp = e.get("cfp") or {}
        yield evento(
            e["nome"], e["inicio"], e.get("fim"), e.get("cidade"), "Brasil", e.get("site") or e.get("fonte"),
            uf=e.get("uf"), format=sem_acento(e.get("formato")).replace("hibrido", "híbrido"),
            online=sem_acento(e.get("formato")) == "online", description=limpar(e.get("resumo")),
            category="Privacidade" if e.get("tema") == "Privacidade" else None,
            venue=e.get("local"), cfp_url=cfp.get("url"), cfp_until=cfp.get("ate") or cfp.get("fim"),
            verified=True)


def radar_br():
    dados = json.loads(baixar(f"{GITHUB}/jeffersonbb/eventos-infosec-privacidade-brasil/main/eventos.json"))
    return [{"name": e["nome"], "previsao": e["previsao"], "city": e.get("cidade", ""), "uf": e.get("uf", ""),
             "category": e.get("tema") or "Cibersegurança", "url": e["site"]}
            for e in dados["a_confirmar"] if e.get("previsao") and e.get("site", "").startswith("http")]


def first():
    texto = re.sub(r"(?s)<(script|style).*?</\1>", " ", baixar("https://www.first.org/events/"))
    links = re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', texto, re.S)
    por_nome = {limpar(t): u for u, t in links if limpar(t)}
    linhas = [limpar(x) for x in re.sub(r"<[^>]+>", "\n", texto).split("\n")]
    linhas = [x for x in linhas if x]
    ultimo = 0
    for i in range(1, len(linhas) - 1):
        if not re.fullmatch(r", [A-Z]{2}", linhas[i]):
            continue
        bloco = linhas[max(ultimo, i - 7):i - 1]
        ultimo = i + 1
        bloco = [b for b in bloco if not re.fullmatch(
            r"Program|Registration|Publications|–|[A-Z][a-z]+ \d+(, \d{4})?|\d+, \d{4}|Hosted by.*", b)]
        enderecos = [b for b in bloco if re.fullmatch(r"[\w.-]+\.[a-z]{2,}/\S*", b)]
        nomes = [b for b in bloco if b not in enderecos]
        trecho = " ".join(linhas[i + 1:i + 4])
        achou = re.match(r"([A-Z][a-z]+ \d+)(?:, (\d{4}))?(?: – ((?:[A-Z][a-z]+ )?\d+), (\d{4}))?", trecho)
        ano = achou and (achou[4] or achou[2])
        if not (nomes and ano):
            continue
        dias = datas_em_ingles(f"{achou[1]} - {achou[3] or achou[1]}", int(ano))
        nome = re.sub(r"\s*-\s*SAVE THE DATE.*", "", nomes[-1], flags=re.I)
        url = f"https://{enderecos[-1]}" if enderecos else por_nome.get(nomes[-1], "")
        url = url if url.startswith("http") else "https://www.first.org" + (url or "/events/")
        if dias:
            yield evento(nome, *dias, linhas[i - 1], pais_pt(linhas[i][2:]), url,
                         category="CSIRT & Defesa", verified=True)


def owasp():
    for grupo in ler_yaml(f"{GITHUB}/OWASP/owasp.github.io/main/_data/events.yml"):
        for e in grupo.get("events") or []:
            nome, _, local = str(e["name"]).partition(" - ")
            ano = re.search(r"20\d\d", str(e.get("dates")))
            dias = ano and datas_em_ingles(re.sub(r",?\s*20\d\d", "", e["dates"]), int(ano[0]))
            if not dias:
                continue
            cidade, pais = separar_local(local)
            if re.search(r", [A-Z]{2}$", local):
                pais = "Estados Unidos"
            if not pais and "portugal" in nome.lower():
                pais = "Portugal"
            yield evento(nome, *dias, cidade, pais, e.get("url") or "https://owasp.org/events/",
                         online="virtual" in nome.lower(), category="AppSec", verified=True)


def bsides():
    pagina, total = 1, 1
    while pagina <= total:
        dados = json.loads(baixar(
            "https://bsides.org/wp-json/tribe/events/v1/events?per_page=50"
            f"&start_date={HOJE.isoformat()}&page={pagina}"))
        total = min(dados.get("total_pages", 1), 10)
        for e in dados["events"]:
            nome = re.sub(r"\s*\([^)]*,[^)]*\)", "", limpar(e["title"]))
            local = e["venue"] if isinstance(e.get("venue"), dict) else {}
            yield evento(nome, e["start_date"][:10], e["end_date"][:10], local.get("city") or "",
                         pais_pt(local.get("country")), e.get("website") or local.get("website") or e["url"],
                         category="Comunidade")
        pagina += 1


# a lista inclui conferências gerais de software e redes
FORA_DO_TEMA = {"WWW", "ATC", "ASE", "ICSE", "ISSTA", "FSE (Software)", "ESEC/FSE", "IMC", "PAM"}


def academicas():
    for e in ler_yaml(f"{GITHUB}/sec-deadlines/sec-deadlines.github.io/master/_data/conferences.yml"):
        dias = e.get("date") and datas_em_ingles(str(e["date"]), int(e["year"]))
        if not dias or e["name"] in FORA_DO_TEMA:
            continue
        cidade, pais = separar_local(e.get("place"))
        online = sem_acento(e.get("place")).startswith(("virtual", "online"))
        nome = e["name"] if len(e["name"]) > 9 else f"{e['name']} {e['year']}"
        descricao = limpar(e.get("description"))
        yield evento(nome, *dias, cidade, pais, e["link"], tipo="academico", online=online,
                     category=categoria(f"{e['name']} {descricao}", "academico"), description=descricao)


def iacr():
    texto = re.sub(r"\r?\n[ \t]", "", baixar("https://iacr.org/events/icalbydate.php"))
    for bloco in texto.split("BEGIN:VEVENT")[1:]:
        campo = dict(re.findall(r"(?m)^([A-Z-]+)(?:;[^:\n]*)?:(.*?)\r?$", bloco))
        try:
            inicio = datetime.strptime(campo["DTSTART"][:8], "%Y%m%d").date()
            fim = datetime.strptime(campo["DTEND"][:8], "%Y%m%d").date() - timedelta(days=1)  # fim exclusivo
        except (KeyError, ValueError):
            continue
        nome = campo.get("SUMMARY", "").replace("\\,", ",")
        cidade, pais = separar_local(campo.get("LOCATION", "").replace("\\,", ","))
        yield evento(nome, inicio.isoformat(), fim.isoformat(), cidade, pais, campo.get("URL", ""),
                     tipo="academico", category=categoria(nome, "academico"))


def developers_events():
    for e in json.loads(baixar("https://developers.events/all-events.json")):
        if not e.get("date") or data_ms(e["date"][0]) < HOJE.isoformat():
            continue
        temas = {sem_acento(t["value"]) for t in e.get("tags") or [] if t.get("key") in ("tech", "topic")}
        de_seg = temas & {"security", "cybersecurity", "infosec", "offensive-security", "application-security",
                          "web-security", "ai-security", "devsecops", "privacy"}
        if not (de_seg or fala_de_seguranca(e["name"])) or FALSO_POSITIVO.search(sem_acento(e["name"])):
            continue
        cfp = e.get("cfp") or {}
        yield evento(e["name"], data_ms(e["date"][0]), data_ms(e["date"][-1]), e.get("city"),
                     pais_pt(e.get("country")), e.get("hyperlink"),
                     online=e.get("country") == "Online" or e.get("location") == "Online",
                     cfp_url=cfp.get("link"), cfp_until=cfp.get("untilDate") and data_ms(cfp["untilDate"]))


def confs_tech():
    for ano in (HOJE.year, HOJE.year + 1):
        try:
            lista = json.loads(baixar(f"{GITHUB}/tech-conferences/conference-data/main/conferences/{ano}/security.json"))
        except urllib.error.HTTPError as erro:
            if erro.code == 404 and ano > HOJE.year:
                continue
            raise
        for e in lista:
            if fala_de_seguranca(f"{e['name']} {e['url']}"):
                yield evento(e["name"], e["startDate"], e.get("endDate"), e.get("city"), pais_pt(e.get("country")),
                             e["url"], online=bool(e.get("online")) and not e.get("city"),
                             cfp_url=e.get("cfpUrl"), cfp_until=e.get("cfpEndDate"))


def cfptime():
    vistos = {}
    for rota in ("upcoming", "cfps"):
        for e in json.loads(baixar(f"https://api.cfptime.org/api/{rota}/")):
            vistos[e["id"]] = e
    for e in vistos.values():
        nome = re.sub(r"^.*Call for Papers\s+", "", limpar(e["name"]), flags=re.I)
        yield evento(nome, (e.get("conf_start_date") or "")[:10], None, e.get("city"),
                     CIDADE_PAIS.get(sem_acento(e.get("city")).strip()) or pais_pt(e.get("country")),
                     e.get("website"), cfp_url=e.get("website"), cfp_until=(e.get("cfp_deadline") or "")[:10])


def ctftime():
    agora = int(datetime.now(timezone.utc).timestamp())
    dados = json.loads(baixar(
        f"https://ctftime.org/api/v1/events/?limit=200&start={agora}&finish={agora + 400 * 86400}"))
    for e in dados:
        cidade, pais = separar_local(e.get("location"))
        if e.get("onsite") and not pais:
            cidade = limpar(e.get("location")).split(",")[-1]
        inicio = datetime.fromisoformat(e["start"]).astimezone(BRASILIA).date().isoformat()
        fim = datetime.fromisoformat(e["finish"]).astimezone(BRASILIA).date().isoformat()
        aberto = {"Open": "Aberto a todos", "Academic": "Para estudantes", "Individual": "Individual",
                  "Prequalified": "Só para classificados"}.get(e.get("restrictions"), "Consulte as regras")
        yield evento(e["title"], inicio, fim, cidade, pais, e.get("url") or e["ctftime_url"],
                     tipo="ctf", online=not e.get("onsite"), category="CTF",
                     description=f"Competição de captura de bandeira. {aberto}.")


def agenda_tech_brasil():
    dados = json.loads(baixar(f"{GITHUB}/agenda-tech-brasil/agenda-tech-brasil/main/src/db/database.json"))
    for ano in dados["eventos"]:
        if ano["ano"] < 2026:
            continue
        for mes in ano["meses"]:
            numero = MESES_PT.get(sem_acento(mes["mes"]))
            for e in mes["eventos"]:
                if numero and e.get("data") and fala_de_seguranca(e["nome"].replace("Laboratório Hacker", "")):
                    dia = [f"{ano['ano']}-{numero:02d}-{int(d):02d}" for d in e["data"]]
                    yield evento(e["nome"], dia[0], dia[-1], e.get("cidade"), "Brasil", e.get("url"),
                                 uf=e.get("uf"), online=e.get("tipo") == "online", format=e.get("tipo"))


def lhc():
    for e in json.loads(baixar("https://eventos.lhc.net.br/api/events")):
        titulo = sem_acento(e["title"])
        temas = " ".join(t for t in e.get("tags") or [] if "hackerspace" not in t)
        rotina = re.search(r"trabalhe no lhc|portas abertas|fundacao|coworking", titulo)
        if rotina or not ("tosconf" in titulo or fala_de_seguranca(f"{titulo} {temas}")):
            continue
        dia = lambda s: datetime.fromtimestamp(s, BRASILIA).date().isoformat()
        yield evento(e["title"], dia(e["start_datetime"]), dia(e.get("end_datetime") or e["start_datetime"]),
                     "Campinas", "Brasil", f"https://eventos.lhc.net.br/event/{e['slug']}", uf="SP",
                     online=(e.get("place") or {}).get("name") == "online", category="Comunidade",
                     description="Encontro do Laboratório Hacker de Campinas.", verified=True)


FONTES = [  # (nome, função, página de crédito), da mais para a menos confiável
    ("Agenda Infosec BR", agenda_br, "https://github.com/jeffersonbb/eventos-infosec-privacidade-brasil"),
    ("FIRST", first, "https://www.first.org/events/"),
    ("OWASP", owasp, "https://owasp.org/events/"),
    ("Security Deadlines", academicas, "https://sec-deadlines.github.io/"),
    ("IACR", iacr, "https://iacr.org/events/"),
    ("Security BSides", bsides, "https://bsides.org/events/"),
    ("developers.events", developers_events, "https://developers.events/"),
    ("Confs.tech", confs_tech, "https://confs.tech/security"),
    ("CFP Time", cfptime, "https://www.cfptime.org/"),
    ("Agenda Tech Brasil", agenda_tech_brasil, "https://github.com/agenda-tech-brasil/agenda-tech-brasil"),
    ("LHC Campinas", lhc, "https://eventos.lhc.net.br/"),
    ("CTFtime", ctftime, "https://ctftime.org/"),
]

# --------------------------------------------------------------- junção


HOSTS_DIVIDIDOS = ("bsides.org", "sessionize.com", "github", "usenix.org", "first.org", "owasp.org", "gartner.com",
                   "itsummit.com.br", "conf42.com", "meetup.com", "sympla.com.br", "doity.com.br", "defcon.org",
                   "lhc.net.br", "enisa.europa.eu", "pretalx.com", "linuxfoundation.org", "glueup.com", "even3",
                   "blackhat.com", "devopsbootcamp.net", "securityleaders.com.br", "acadiau.ca", "luma.com",
                   "google.com", "eventbrite", "nullcon.net", "ieee-security.org", "dfrws.org")


def chave(nome):
    n = re.sub(r"\([^)]*\)", " ", sem_acento(nome)).replace("security bsides", "bsides")
    n = re.sub(r"\b(20\d\d|'?2[678]|\d+(st|nd|rd|th)|\d+[aªºo]|annual|conference|conferencia|edicao|the)\b", " ", n)
    n = re.sub(r"(?<=[a-z])20\d\d\b|(?<=[a-z])2[678]\b", "", n)
    return re.sub(r"[^a-z0-9]", "", n)


def host(url):
    h = urlparse(url).netloc.lower().removeprefix("www.")
    return "" if any(c in h for c in HOSTS_DIVIDIDOS) else h


def dias_entre(a, b):
    return abs((date.fromisoformat(a["start"]) - date.fromisoformat(b["start"])).days)


def mesmo_evento(a, b):
    distancia = dias_entre(a, b)
    if distancia > 45:
        return False
    if (a["type"] == "ctf") != (b["type"] == "ctf"):
        return False
    if "academico" in (a["type"], b["type"]):
        # workshops dividem site e semana com a conferência: só junta se começar no mesmo dia
        mesmo_site = host(a["url"]) and host(a["url"]) == host(b["url"])
        if distancia == 0 and a["type"] == b["type"] and (mesmo_site or (a["city"] == b["city"] and a["end"] == b["end"])):
            return True
    elif distancia <= 4 and host(a["url"]) and host(a["url"]) == host(b["url"]):
        return True
    if a["country"] and b["country"] and a["country"] != b["country"]:
        return False
    ka, kb = chave(a["name"]), chave(b["name"])
    if not ka or not kb:
        return False
    if ka == kb:
        return a["type"] != "ctf" or distancia <= 3
    menor, maior = sorted((ka, kb), key=len)
    return len(menor) >= 6 and distancia <= 10 and maior.startswith(menor)


def juntar(listas):
    """Une as listas em ordem de confiança. O primeiro registro manda; os demais só completam."""
    finais = []
    for e in (x for lista in listas for x in lista):
        igual = next((f for f in finais if mesmo_evento(f, e)), None)
        if igual is None:
            finais.append(dict(e))
            continue
        for campo in ("cfp_url", "cfp_until", "uf", "venue", "country", "city"):
            if e.get(campo) and not igual.get(campo):
                igual[campo] = e[campo]
        if igual["end"] == igual["start"] == e["start"] and e["end"] > e["start"] and not igual.get("verified"):
            igual["end"] = e["end"]
        if dias_entre(igual, e) > 2 and not igual.get("verified"):
            igual["a_confirmar"] = True
            outra = date.fromisoformat(e["start"]).strftime("%d/%m/%Y")
            igual["note"] = f"As fontes divergem: também aparece como {outra}."
    return finais


def carregar_curadoria():
    dados = json.loads((RAIZ / "dados/curadoria.json").read_text(encoding="utf-8"))
    eventos = []
    for bruto in dados["eventos"]:
        e = {"type": "conferencia", "source": "Curadoria", **bruto}
        e["verified"] = not e.get("a_confirmar")
        date.fromisoformat(e["start"]), date.fromisoformat(e["end"])
        eventos.append(e)
    return eventos, dados["radar"]


def coletar(anterior):
    antigos = {}
    for e in anterior.get("events", []):
        antigos.setdefault(e.get("source"), []).append(e)

    def rodar(fonte):
        nome, funcao, _ = fonte
        try:
            eventos = [{**e, "source": nome} for e in funcao() if e and e["start"] >= INICIO_ARQUIVO
                       and (e["end"] >= HOJE.isoformat() or e["country"] == "Brasil" or (e.get("verified") and e["country"]))]
            if not eventos and antigos.get(nome):
                raise ValueError("não devolveu nenhum evento; o formato pode ter mudado")
            return eventos, None
        except Exception as erro:  # uma fonte fora do ar não derruba a agenda
            return antigos.get(nome, []), f"{type(erro).__name__}: {erro}"[:200]

    with ThreadPoolExecutor(8) as fila:
        resultados = list(fila.map(rodar, FONTES))
    listas, saude = [], []
    for (nome, _, pagina), (eventos, erro) in zip(FONTES, resultados):
        if not erro:  # o que já aconteceu some das fontes, mas fica no nosso arquivo
            eventos = eventos + [e for e in antigos.get(nome, []) if e["end"] < HOJE.isoformat()]
        listas.append(eventos)
        saude.append({"name": nome, "url": pagina, "events": len(eventos), "ok": not erro})
        print(f"{'ok  ' if not erro else 'ERRO'} {nome:20} {len(eventos):4}  {erro or ''}")
    return listas, saude


def situacao(e):
    if e["end"] < HOJE.isoformat():
        return "ENCERRADO"
    if e.get("a_confirmar"):
        return "DATA A CONFIRMAR"
    return "CONFIRMADO" if e.get("verified") else "DIVULGADO"


def montar_radar(proprio, eventos):
    try:
        lista = radar_br() + proprio
    except Exception as erro:
        print(f"ERRO radar: {erro}")
        lista = proprio
    futuros = [chave(e["name"]) for e in eventos if e["country"] == "Brasil" and e["end"] >= HOJE.isoformat()]
    saida, vistos = [], set()
    for r in lista:
        k = chave(r["name"])
        if k not in vistos and not any(f.startswith(k) or k.startswith(f) for f in futuros if f):
            vistos.add(k)
            saida.append({**r, "name": re.sub(r"\s+20\d\d$", "", r["name"])})
    return sorted(saida, key=lambda r: sem_acento(r["name"]))


def gerar_ics(eventos):
    def esc(t):
        return re.sub(r"([\\;,])", r"\\\1", str(t)).replace("\n", " ")

    def dobrar(linha):
        partes, atual = [], ""
        for c in linha:
            if len((atual + c).encode()) > 73:
                partes.append(atual)
                atual = " "
            atual += c
        return "\r\n".join([*partes, atual])

    linhas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Be Safe Academy//Cyber Agenda//PT-BR",
              "X-WR-CALNAME:Cyber Agenda | Be Safe Academy", "REFRESH-INTERVAL;VALUE=DURATION:P1D"]
    for e in eventos:
        fim = date.fromisoformat(e["end"]) + timedelta(days=1)
        local = ", ".join(x for x in (e.get("venue"), e["city"], e.get("uf"), e["country"]) if x)
        linhas += [
            "BEGIN:VEVENT", f"UID:{e['id']}@cyber-agenda", f"DTSTAMP:{HOJE:%Y%m%d}T000000Z",
            f"DTSTART;VALUE=DATE:{e['start'].replace('-', '')}", f"DTEND;VALUE=DATE:{fim:%Y%m%d}",
            f"SUMMARY:{esc(e['name'])}", f"LOCATION:{esc(local)}",
            f"DESCRIPTION:{esc(e['description'] + ' Situação: ' + e['status'].lower() + '.')}",
            f"URL:{e['url']}", "TRANSP:TRANSPARENT", "END:VEVENT"]
    return "\r\n".join(dobrar(x) for x in [*linhas, "END:VCALENDAR"]) + "\r\n"


def main():
    try:
        anterior = json.loads(SAIDA.read_text(encoding="utf-8"))
    except FileNotFoundError:
        anterior = {}
    curados, radar = carregar_curadoria()
    listas, saude = coletar(anterior)
    if not any(s["ok"] for s in saude):
        sys.exit("Todas as fontes falharam. Nada foi publicado.")
    eventos = juntar([curados, *listas])
    limite_ctf = (HOJE - timedelta(days=30)).isoformat()
    eventos = [e for e in eventos if e["type"] != "ctf" or e["end"] >= limite_ctf]
    for e in eventos:
        e["country"] = e["country"] or "A definir"
        e["city"] = e["city"] or e["country"]
        e["status"] = situacao(e)
        base = f"{chave(e['name'])}|{e['start'][:4]}|{e['country']}|{e['start'] if e['type'] == 'ctf' else ''}"
        e["id"] = hashlib.sha1(base.encode()).hexdigest()[:12]
        if e.get("cfp_until", "9999") < HOJE.isoformat():
            e.pop("cfp_url", None), e.pop("cfp_until", None)
    eventos.sort(key=lambda e: (e["start"], sem_acento(e["name"])))
    futuros = [e for e in eventos if e["status"] != "ENCERRADO"]
    pacote = {"updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "sources": saude, "radar": montar_radar(radar, eventos), "events": eventos}
    SAIDA.write_text(json.dumps(pacote, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    (RAIZ / "agenda.ics").write_text(gerar_ics(futuros), encoding="utf-8", newline="")
    (RAIZ / "agenda-brasil.ics").write_text(
        gerar_ics([e for e in futuros if e["country"] == "Brasil"]), encoding="utf-8", newline="")
    brasil = sum(e["country"] == "Brasil" for e in futuros)
    print(f"\n{len(futuros)} futuros ({brasil} no Brasil), {len(eventos) - len(futuros)} encerrados, "
          f"{len(pacote['radar'])} no radar")


if __name__ == "__main__":
    main()
