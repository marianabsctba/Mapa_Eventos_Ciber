(function () {
  "use strict";

  var $ = function (id) { return document.getElementById(id); };
  var PASSO = 24;
  var ESTADOS = {
    AC: "Acre", AL: "Alagoas", AP: "Amapá", AM: "Amazonas", BA: "Bahia", CE: "Ceará", DF: "Distrito Federal",
    ES: "Espírito Santo", GO: "Goiás", MA: "Maranhão", MT: "Mato Grosso", MS: "Mato Grosso do Sul",
    MG: "Minas Gerais", PA: "Pará", PB: "Paraíba", PR: "Paraná", PE: "Pernambuco", PI: "Piauí",
    RJ: "Rio de Janeiro", RN: "Rio Grande do Norte", RS: "Rio Grande do Sul", RO: "Rondônia", RR: "Roraima",
    SC: "Santa Catarina", SP: "São Paulo", SE: "Sergipe", TO: "Tocantins"
  };
  var TIPOS = { conferencia: "Conferência", academico: "Acadêmico", ctf: "CTF" };
  var AJUDA = {
    "CONFIRMADO": "Data conferida no site oficial ou publicada pelo próprio organizador",
    "DIVULGADO": "Data publicada em um calendário da comunidade",
    "DATA A CONFIRMAR": "Fonte secundária ou fontes que divergem",
    "ENCERRADO": "Este evento já aconteceu"
  };
  var CAMPOS = ["busca", "onde", "mes", "tipo", "extra"];
  var futuros = [], passados = [], radar = [];
  var lugar = "", visiveis = PASSO, visiveisArquivo = PASSO;

  function hoje() {
    var d = new Date();
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }
  function dia(iso) { return new Date(iso + "T12:00:00"); }
  function normal(t) { return String(t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase(); }
  function plural(n, um, varios) { return n + " " + (n === 1 ? um : varios); }
  function no(tag, classe, texto) {
    var e = document.createElement(tag);
    if (classe) e.className = classe;
    if (texto != null) e.textContent = texto;
    return e;
  }
  function link(texto, url, classe) {
    var a = no("a", classe, texto);
    a.href = /^https?:\/\//.test(url) ? url : "#";
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    return a;
  }

  function periodo(e) {
    var a = dia(e.start), b = dia(e.end), m = { day: "numeric", month: "short", year: "numeric" };
    if (e.start === e.end) return a.toLocaleDateString("pt-BR", m);
    if (e.start.slice(0, 7) === e.end.slice(0, 7)) return a.getDate() + " a " + b.toLocaleDateString("pt-BR", m);
    return a.toLocaleDateString("pt-BR", { day: "numeric", month: "short" }) + " a " + b.toLocaleDateString("pt-BR", m);
  }
  function local(e) {
    if (e.country === "Online") return "Online";
    if (e.country === "A definir") return e.city === "A definir" ? "Local a definir" : e.city;
    if (e.uf) return e.city + ", " + e.uf;
    return e.city === e.country ? e.city : e.city + ", " + e.country;
  }
  function falta(e) {
    var d = Math.round((dia(e.start) - dia(hoje())) / 864e5);
    if (d < 0) return "acontecendo agora";
    return d === 0 ? "é hoje" : d === 1 ? "é amanhã" : d <= 60 ? "em " + d + " dias" : "";
  }
  function agendaGoogle(e) {
    var fim = dia(e.end);
    fim.setDate(fim.getDate() + 1);
    var f = function (d) { return d.getFullYear() + String(d.getMonth() + 1).padStart(2, "0") + String(d.getDate()).padStart(2, "0"); };
    return "https://calendar.google.com/calendar/render?" + new URLSearchParams({
      action: "TEMPLATE", text: e.name, dates: f(dia(e.start)) + "/" + f(fim), location: local(e),
      details: e.description + "\n" + e.url
    });
  }
  function cfpAberto(e) { return Boolean(e.cfp_url && (!e.cfp_until || e.cfp_until >= hoje())); }

  function cartao(e) {
    var br = e.country === "Brasil", c = no("article", "card" + (br ? " br" : ""));
    var topo = no("div", "tags");
    topo.append(no("span", "tag forte", br ? "Brasil" : e.country === "Online" ? "Online" : "Exterior"), no("span", "tag", e.category));
    if (e.type === "academico" && e.category !== "Pesquisa acadêmica") topo.append(no("span", "tag", "Acadêmico"));
    if (e.format === "híbrido") topo.append(no("span", "tag", "Híbrido"));
    var data = no("p", "date", periodo(e)), f = e.passado ? "" : falta(e);
    if (f) data.append(no("small", "", f));
    c.append(topo, data, no("h3", "", e.name), no("p", "place", local(e)), no("p", "desc", e.description));
    if (e.note) c.append(no("p", "aviso", e.note));
    if (!e.passado && cfpAberto(e)) {
      c.append(link("Palestre: chamada aberta" + (e.cfp_until ? " até " + dia(e.cfp_until).toLocaleDateString("pt-BR") : ""), e.cfp_url, "cfp"));
    }
    var pe = no("div", "cta"), acoes = no("div", "acoes"), situacao = no("span", "status s-" + normal(e.status).split(" ")[0], e.status.toLowerCase());
    situacao.title = AJUDA[e.status] || "";
    acoes.append(link("Site do evento", e.url));
    if (!e.passado) acoes.append(link("Pôr na agenda", agendaGoogle(e)));
    pe.append(acoes, situacao);
    c.append(pe);
    return c;
  }

  function vazio(texto) {
    var d = no("div", "empty", texto), b = no("button", "", "Limpar filtros");
    b.onclick = limpar;
    d.append(b);
    return d;
  }

  function passa(e, semLugar) {
    var br = e.country === "Brasil", onde = $("onde").value, extra = $("extra").value;
    if (onde === "brasil" && !br) return false;
    if (onde === "exterior" && (br || e.country === "Online")) return false;
    if (onde === "online" && e.country !== "Online" && e.format !== "híbrido") return false;
    if ($("mes").value && !(e.start.slice(0, 7) <= $("mes").value && e.end.slice(0, 7) >= $("mes").value)) return false;
    if ($("tipo").value && e.type !== $("tipo").value) return false;
    if (extra === "cfp" && !cfpAberto(e)) return false;
    if (extra === "confirmado" && e.status !== "CONFIRMADO") return false;
    if (!semLugar && lugar && (ESTADOS[lugar] ? !(br && e.uf === lugar) : e.country !== lugar)) return false;
    return normal($("busca").value).split(/\s+/).every(function (p) { return e.indice.includes(p); });
  }

  function pintarMapa(caixa, contagem, nomes) {
    var maior = Math.max.apply(null, Object.values(contagem).concat(1));
    caixa.querySelectorAll("[data-lugar]").forEach(function (forma) {
      var k = forma.dataset.lugar, n = contagem[k] || 0;
      forma.setAttribute("class", (n ? "tem" : "") + (lugar === k ? " ativo" : ""));
      forma.style.setProperty("--f", n ? (30 + 70 * Math.sqrt(n / maior)).toFixed(0) + "%" : "0%");
      var texto = (nomes[k] || k) + ": " + plural(n, "evento", "eventos");
      forma.setAttribute("aria-label", texto);
      forma.dataset.dica = texto;
      if (n) { forma.setAttribute("tabindex", "0"); forma.setAttribute("role", "button"); forma.setAttribute("aria-pressed", String(lugar === k)); }
      else ["tabindex", "role", "aria-pressed"].forEach(function (a) { forma.removeAttribute(a); });
    });
    caixa.querySelectorAll("[data-rotulo]").forEach(function (t) {
      var n = contagem[t.dataset.rotulo];
      t.textContent = t.dataset.rotulo + (n ? " " + n : "");
      t.setAttribute("class", n ? "tem" : "");
    });
  }
  function fichas(caixa, contagem, nomes, limite) {
    caixa.replaceChildren.apply(caixa, Object.entries(contagem).sort(function (a, b) {
      return b[1] - a[1] || a[0].localeCompare(b[0]);
    }).slice(0, limite).map(function (par) {
      var b = no("button", "ficha", (nomes[par[0]] || par[0]) + " ");
      b.append(no("b", "", par[1]));
      b.setAttribute("aria-pressed", String(lugar === par[0]));
      b.onclick = function () { escolher(par[0]); };
      return b;
    }));
  }

  function desenhar() {
    var base = futuros.filter(function (e) { return passa(e, true); }), uf = {}, pais = {};
    base.forEach(function (e) {
      if (e.country === "Brasil" && e.uf) uf[e.uf] = (uf[e.uf] || 0) + 1;
      if (["Brasil", "Online", "A definir"].indexOf(e.country) < 0) pais[e.country] = (pais[e.country] || 0) + 1;
    });
    var noBrasil = base.filter(function (e) { return e.country === "Brasil"; }).length;
    pintarMapa($("mapaBrasil"), uf, ESTADOS);
    pintarMapa($("mapaMundo"), pais, {});
    fichas($("fichasBrasil"), uf, ESTADOS, 12);
    fichas($("fichasMundo"), pais, {}, 12);
    $("totalBrasil").textContent = noBrasil;
    $("totalMundo").textContent = Object.values(pais).reduce(function (a, b) { return a + b; }, 0);

    var filtrado = Boolean(lugar || CAMPOS.some(function (c) { return $(c).value; }));
    var lista = lugar ? base.filter(function (e) { return passa(e); }) : base;
    $("limpar").hidden = !filtrado;
    $("lugarAtivo").hidden = !lugar;
    $("lugarAtivo").textContent = lugar ? (ESTADOS[lugar] || lugar) + " ×" : "";
    $("mostrando").textContent = plural(lista.length, "evento", "eventos");

    // sem filtro, o Brasil abre a página
    var destaque = filtrado ? [] : lista.filter(function (e) { return e.country === "Brasil"; }).slice(0, 6);
    $("destaque").hidden = !destaque.length;
    $("gradeBrasil").replaceChildren.apply($("gradeBrasil"), destaque.map(cartao));

    var grade = $("grade"), mes = "";
    grade.replaceChildren();
    if (!lista.length) grade.append(vazio("Nenhum evento futuro com esses filtros."));
    lista.slice(0, visiveis).forEach(function (e) {
      var m = e.start < hoje() ? hoje().slice(0, 7) : e.start.slice(0, 7);
      if (m !== mes) {
        mes = m;
        grade.append(no("h3", "mes", dia(m + "-02").toLocaleDateString("pt-BR", { month: "long", year: "numeric" })));
      }
      grade.append(cartao(e));
    });
    $("mais").hidden = lista.length <= visiveis;
    $("mais").textContent = "Mostrar mais (" + (lista.length - visiveis) + " restantes)";

    var antigos = passados.filter(function (e) { return passa(e); });
    $("contaArquivo").textContent = plural(antigos.length, "evento", "eventos");
    $("gradeArquivo").replaceChildren.apply($("gradeArquivo"), antigos.slice(0, visiveisArquivo).map(cartao));
    $("maisArquivo").hidden = antigos.length <= visiveisArquivo;

    var p = new URLSearchParams();
    CAMPOS.forEach(function (c) { if ($(c).value) p.set(c, $(c).value); });
    if (lugar) p.set("lugar", lugar);
    history.replaceState(null, "", p.size || String(p) ? "?" + p : location.pathname);
  }

  function filtrar() { visiveis = PASSO; visiveisArquivo = PASSO; desenhar(); }
  function escolher(k) {
    lugar = lugar === k ? "" : k;
    $("onde").value = "";
    filtrar();
    if (lugar) $("agenda").scrollIntoView();
  }
  function limpar() {
    CAMPOS.forEach(function (c) { $(c).value = ""; });
    lugar = "";
    filtrar();
  }

  function ligarMapa(caixa) {
    var dica = $("dica");
    function alvo(ev) { return ev.target.closest && ev.target.closest(".tem[data-lugar]"); }
    caixa.addEventListener("click", function (ev) { var f = alvo(ev); if (f) escolher(f.dataset.lugar); });
    caixa.addEventListener("keydown", function (ev) {
      var f = alvo(ev);
      if (f && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); escolher(f.dataset.lugar); }
    });
    caixa.addEventListener("pointermove", function (ev) {
      var f = ev.target.closest("[data-lugar]");
      dica.hidden = !f;
      if (!f) return;
      dica.textContent = f.dataset.dica;
      dica.style.left = Math.min(ev.clientX + 14, innerWidth - dica.offsetWidth - 8) + "px";
      dica.style.top = ev.clientY + 14 + "px";
    });
    caixa.addEventListener("pointerleave", function () { dica.hidden = true; });
  }

  function mostrarRadar() {
    $("contaRadar").textContent = plural(radar.length, "evento", "eventos");
    $("listaRadar").replaceChildren.apply($("listaRadar"), radar.map(function (r) {
      var li = no("li");
      li.append(link(r.name, r.url), no("span", "", r.city + (ESTADOS[r.uf] ? ", " + r.uf : "")), no("p", "", r.previsao));
      return li;
    }));
  }

  function iniciar(dados) {
    var agora = hoje();
    dados.events.forEach(function (e) {
      e.passado = e.end < agora;
      if (e.passado) e.status = "ENCERRADO";
      e.indice = normal([e.name, e.city, e.uf, ESTADOS[e.uf], e.country, e.category, TIPOS[e.type], e.description, e.venue].join(" "));
      (e.passado ? passados : futuros).push(e);
    });
    passados.reverse();
    radar = dados.radar || [];
    Array.from(new Set(futuros.map(function (e) { return e.start < agora ? agora.slice(0, 7) : e.start.slice(0, 7); }))).sort().forEach(function (m) {
      $("mes").append(new Option(dia(m + "-02").toLocaleDateString("pt-BR", { month: "long", year: "numeric" }), m));
    });
    var p = new URLSearchParams(location.search);
    CAMPOS.forEach(function (c) { if (p.has(c)) $(c).value = p.get(c); });
    lugar = p.get("lugar") || "";
    $("resumoTotal").textContent = futuros.length;
    $("resumoBrasil").textContent = futuros.filter(function (e) { return e.country === "Brasil"; }).length;
    $("resumoCfp").textContent = futuros.filter(cfpAberto).length;
    $("atualizado").textContent = "Atualizado em " + new Date(dados.updated_at).toLocaleString("pt-BR", { dateStyle: "long", timeStyle: "short" });
    $("fontes").replaceChildren.apply($("fontes"), (dados.sources || []).map(function (s) {
      var li = no("li");
      li.append(link(s.name, s.url));
      if (!s.ok) li.append(" (fora do ar na última coleta)");
      return li;
    }));
    mostrarRadar();
    desenhar();
  }

  function ler(url, tipo) {
    return fetch(url, { cache: "no-cache" }).then(function (r) {
      if (!r.ok) throw Error(url + " " + r.status);
      return r[tipo]();
    });
  }

  $("busca").addEventListener("input", filtrar);
  CAMPOS.slice(1).forEach(function (c) { $(c).addEventListener("change", filtrar); });
  $("limpar").onclick = limpar;
  $("lugarAtivo").onclick = function () { lugar = ""; filtrar(); };
  $("mais").onclick = function () { visiveis += PASSO; desenhar(); };
  $("maisArquivo").onclick = function () { visiveisArquivo += PASSO; desenhar(); };
  document.querySelectorAll("[data-ics]").forEach(function (a) {
    var url = new URL(a.dataset.ics, location.href).href;
    a.href = "https://calendar.google.com/calendar/r?cid=" + encodeURIComponent(url.replace(/^https?:/, "webcal:"));
  });

  var mapas = [["mapaBrasil", "brasil"], ["mapaMundo", "mundo"]].map(function (m) {
    return ler("assets/maps/" + m[1] + ".svg", "text").then(function (svg) {
      $(m[0]).innerHTML = svg;
      ligarMapa($(m[0]));
    }).catch(function () { $(m[0]).textContent = "Mapa indisponível. Use os botões abaixo."; });
  });
  Promise.all([ler("events.json", "json")].concat(mapas)).then(function (r) { iniciar(r[0]); }).catch(function (erro) {
    console.error(erro);
    $("grade").replaceChildren(no("div", "empty", "Não foi possível carregar a agenda. Recarregue a página em instantes."));
  });
})();
