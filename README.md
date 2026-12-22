# Cyber Agenda

Agenda e mapa de eventos de cibersegurança no Brasil e no mundo, atualizados todo dia.

**Site:** https://marianabsctba.github.io/Mapa_Eventos_Ciber/

## Como funciona

`update_events.py` roda diariamente no GitHub Actions, consulta as fontes abaixo, une os eventos repetidos e publica:

- `events.json`: dados do site
- `agenda.ics` e `agenda-brasil.ics`: calendários para assinar

| Fonte | O que traz |
|---|---|
| `dados/curadoria.json` | Datas conferidas à mão nos sites oficiais. Prevalece sobre todas as outras |
| [Agenda Infosec BR](https://github.com/jeffersonbb/eventos-infosec-privacidade-brasil) (MIT) | Brasil: segurança, privacidade e LGPD |
| [FIRST](https://www.first.org/events/) e [OWASP](https://owasp.org/events/) | Eventos oficiais das duas organizações |
| [Security BSides](https://bsides.org/events/) | BSides do mundo todo |
| [Security Deadlines](https://sec-deadlines.github.io/) e [IACR](https://iacr.org/events/) | Conferências acadêmicas |
| [developers.events](https://developers.events/), [Confs.tech](https://confs.tech/security) e [CFP Time](https://www.cfptime.org/) | Conferências e chamadas de palestras |
| [Agenda Tech Brasil](https://github.com/agenda-tech-brasil/agenda-tech-brasil) e [LHC](https://eventos.lhc.net.br/) | Comunidade brasileira |
| [CTFtime](https://ctftime.org/) | CTFs |

Se uma fonte sair do ar, os eventos dela são mantidos da última coleta que funcionou.

## Situação de cada data

- **Confirmado:** conferida no site oficial ou publicada pelo organizador ou pela Agenda Infosec BR, que registra a fonte de cada data
- **Divulgado:** publicada em um calendário da comunidade
- **Data a confirmar:** fonte secundária, ou fontes que divergem
- **Radar:** evento recorrente sem data oficial. Não recebe data inventada

## Incluir um evento

Abra uma [issue](https://github.com/marianabsctba/Mapa_Eventos_Ciber/issues/new?template=indicar-evento.yml) ou acrescente uma linha em `dados/curadoria.json`.

## Rodar localmente

```
pip install -r requirements.txt
python -m unittest discover -s testes
python update_events.py
python -m http.server 8000
```

Mapas: malha do IBGE e Natural Earth (via world-atlas), gerados por `ferramentas/gerar_mapas.py`.
