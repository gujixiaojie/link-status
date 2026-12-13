#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从 Upptime 的 api/ 数据目录生成自定义状态页：
  - <gh-pages>/api-data.json   聚合数据（页面直接读取，不再调 GitHub API）
  - <gh-pages>/index.html      自建页面（密码门 / 搜索 / 只看故障 / 暗色 / 分组 / 排序）

用法：python scripts/build_page.py [仓库根目录] [gh-pages 目录]
"""

import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

SALT_B64 = "x/cY1/bAkKKTJaOXTChMmQ=="
GOOD_HASHES = [
    "T66hslhYzr0ySI32ygw9zzDk1V5Y3/jSdSrcKCNE1q8=",
    "Dncpm015G5xYUr04cvus2jfONNNmMv2f8w1jodEgYu4=",
]


def parse_yaml_sites(text):
    sites, name = [], None
    for line in text.split("\n"):
        m = re.match(r"\s+- name:\s*(.+)$", line)
        if m:
            name = m.group(1).strip()
        u = re.match(r"\s+url:\s*(.+)$", line)
        if u and name:
            sites.append((name, u.group(1).strip()))
            name = None
    return sites


def shield_value(raw):
    """从 shields.io endpoint JSON 里取出数值（'100%' / '852 ms' / '0.08%'）"""
    try:
        data = json.loads(raw)
    except Exception:
        return None
    msg = str(data.get("message", "")).strip()
    if not msg:
        return None
    if "%" in msg:
        try:
            return float(msg.replace("%", ""))
        except ValueError:
            return None
    m = re.search(r"\d+", msg)
    return int(m.group(0)) if m else None


def norm_url(u):
    """URL 归一化，用于跨目录匹配（忽略协议、www、大小写、末尾斜杠）"""
    u = u.strip().lower().rstrip("/")
    u = re.sub(r"^https?://", "", u)
    u = re.sub(r"^www\.", "", u)
    return u


def load_url_slug_map(repo_root):
    """Upptime 会把站点名 slug 化后作为目录名（如「12光影」→「12」、「AcFun」→「ac-fun」），
    目录名与配置里的中文名对不上。用 history/*.yml 里的 url 反查真实目录名与实时状态。"""
    mapping = {}
    hdir = os.path.join(repo_root, "history")
    if not os.path.isdir(hdir):
        return mapping
    for fn in os.listdir(hdir):
        if not fn.endswith(".yml"):
            continue
        try:
            txt = open(os.path.join(hdir, fn), encoding="utf-8").read()
        except Exception:
            continue
        mu = re.search(r"^url:\s*(\S+)", txt, re.M)
        ms = re.search(r"^status:\s*(\S+)", txt, re.M)
        if mu:
            mapping[norm_url(mu.group(1))] = {
                "dir": fn[:-4],
                "status": ms.group(1).strip() if ms else None,
            }
    return mapping


def read_status(history_file_path):
    """history/<站点名>.yml 里的 status 字段：up / down，代表最近一次探测结果"""
    try:
        txt = open(history_file_path, encoding="utf-8").read()
    except Exception:
        return None
    ms = re.search(r"^status:\s*(\S+)", txt, re.M)
    return ms.group(1).strip() if ms else None


def read_shield(api_dir, site, filename):
    path = os.path.join(api_dir, site, filename)
    if not os.path.isfile(path):
        return None
    try:
        return shield_value(open(path, encoding="utf-8").read())
    except Exception:
        return None


def latest_probe(repo_root):
    """扫描 history/*.yml 的 lastUpdated，取全部站点里最新的一次探测时间（UTC ISO）。
    这是“数据真正有多新”的唯一可信来源，页面据此显示最后更新并判断是否过期。"""
    hdir = os.path.join(repo_root, "history")
    if not os.path.isdir(hdir):
        return None
    newest = None
    for fn in os.listdir(hdir):
        if not fn.endswith(".yml"):
            continue
        try:
            txt = open(os.path.join(hdir, fn), encoding="utf-8").read()
        except Exception:
            continue
        m = re.search(r"^lastUpdated:\s*(\S+)", txt, re.M)
        if not m:
            continue
        val = m.group(1).strip().strip('"')
        if newest is None or val > newest:
            newest = val
    return newest


def build_data(repo_root):
    api_dir = os.path.join(repo_root, "api")
    yml = open(os.path.join(repo_root, ".upptimerc.yml"), encoding="utf-8").read()
    sites = parse_yaml_sites(yml)
    slug_map = load_url_slug_map(repo_root)

    rows = []
    for name, url in sites:
        # 配置名里为避开 Upptime slug 撞名而加了 ASCII 前缀（"mgtv · 芒果TV"），展示时去掉
        display = name.split("·")[-1].strip() if "·" in name else name
        # 真实数据目录可能是 slug 后的名字，先按 URL 反查，再退回原名
        info = slug_map.get(norm_url(url))
        slot = info["dir"] if info else name
        if not os.path.isdir(os.path.join(api_dir, slot)):
            slot = name
        # 以 history 里的 status 判定"此刻是否故障"，避免仅因当天有过短暂失败就误标故障
        status = info["status"] if info else None
        if status is None:
            status = read_status(os.path.join(repo_root, "history", f"{slot}.yml"))
        rt_day = read_shield(api_dir, slot, "response-time-day.json")
        rt_overall = read_shield(api_dir, slot, "response-time.json")
        # 站点完全不可达时 Uptime 写的是 0 ms，那是“没有响应”而不是“很快”，
        # 必须归一成空值，否则页面会把它当最快站点排到最前。
        if rt_day is not None and rt_day <= 0:
            rt_day = None
        if rt_overall is not None and rt_overall <= 0:
            rt_overall = None
        rows.append(
            {
                "name": display,
                "url": url,
                "status": status,
                "uptime_day": read_shield(api_dir, slot, "uptime-day.json"),
                "uptime_overall": read_shield(api_dir, slot, "uptime.json"),
                "rt_day": rt_day,
                "rt_overall": rt_overall,
            }
        )
    return rows


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>追剧监控 · 网站可用性状态</title>
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>%F0%9F%93%A1</text></svg>">
<script>
(function () {
  // 清理旧版 Upptime/Sapper 遗留的 Service Worker 与缓存，否则会一直吃旧页面
  try {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.getRegistrations().then(function (rs) {
        rs.forEach(function (r) { r.unregister(); });
      });
    }
    if (window.caches) {
      caches.keys().then(function (ks) {
        ks.forEach(function (k) { caches.delete(k); });
      });
    }
  } catch (e) {}

  var GOOD_HASHES = __HASHES__;
  var SALT_B64 = "__SALT__";
  var DATA_URL = "./api-data.json";

  var DATA = null;

  function esc(s) {
    return String(s === null || s === undefined ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function fmtPct(v) {
    if (v === null || v === undefined) return "待初始化";
    return Number(v).toFixed(2) + "%";
  }

  function fmtRt(v) {
    if (v === null || v === undefined) return "—";
    return Math.round(Number(v)) + " ms";
  }

  // 把 UTC ISO 时间转成北京时间的 "YYYY-MM-DD HH:MM"
  function beijing(iso) {
    if (!iso) return "";
    var t = Date.parse(iso);
    if (isNaN(t)) return "";
    var d = new Date(t + 8 * 3600 * 1000);
    function p(n) { return (n < 10 ? "0" : "") + n; }
    return d.getUTCFullYear() + "-" + p(d.getUTCMonth() + 1) + "-" + p(d.getUTCDate()) +
      " " + p(d.getUTCHours()) + ":" + p(d.getUTCMinutes());
  }

  function card(s) {
    var hasData = s.uptime_day !== null && s.uptime_day !== undefined;
    var unknown = !hasData;
    // 是否"此刻故障"以最近一次探测的 status 为准；没有 status 才退回当天可用率
    var fault = hasData && (s.status ? s.status === "down" : s.uptime_day < 100);
    var border = unknown ? "#cbd5e0" : (fault ? "#e53e3e" : "#38a169");
    var slow = s.rt_overall !== null && s.rt_overall !== undefined && s.rt_overall > 2000;
    var rtColor = slow ? "#d69e2e" : "#4a5568";
    var rtWeight = slow ? "700" : "400";
    var badge = unknown ? "待初始化" : (fault ? "故障" : "正常");
    var badgeBg = unknown ? "#edf2f7" : (fault ? "#fff5f5" : "#f0fff4");
    var badgeColor = unknown ? "#718096" : (fault ? "#c53030" : "#276749");

    return '<div class="card" data-name="' + esc(s.name) + '" data-fault="' + (fault ? "1" : "0") + '"' +
      ' data-unknown="' + (unknown ? "1" : "0") + '" style="border-left-color:' + border + ';">' +
      '<div class="row"><a class="site" href="' + esc(s.url) + '" target="_blank" rel="noopener noreferrer">' +
      esc(s.name) + '</a><span class="badge" style="background:' + badgeBg + ';color:' + badgeColor + ';">' +
      badge + '</span></div>' +
      '<div class="meta">可用率 <b>' + fmtPct(s.uptime_overall) + '</b>' +
      '<span class="sep">·</span>平均响应 <b style="color:' + rtColor + ';font-weight:' + rtWeight + ';">' +
      fmtRt(s.rt_overall) + '</b></div>' +
      '</div>';
  }

  function render(data, builtAt, lastProbe) {
    DATA = data;
    var ok = [], bad = [], unk = [];
    data.forEach(function (s) {
      var hasData = s.uptime_day !== null && s.uptime_day !== undefined;
      if (!hasData) unk.push(s);
      else if (s.status ? s.status === "down" : s.uptime_day < 100) bad.push(s);
      else ok.push(s);
    });
    var byRt = function (a, b) {
      var x = a.rt_overall === null || a.rt_overall === undefined ? Infinity : a.rt_overall;
      var y = b.rt_overall === null || b.rt_overall === undefined ? Infinity : b.rt_overall;
      if (x === y) return a.name.localeCompare(b.name);
      return x - y;
    };
    ok.sort(byRt); bad.sort(byRt); unk.sort(byRt);

    var html = "";
    html += '<header class="hd"><h1>追剧监控 <span>网站可用性状态</span></h1>' +
      '<p>每 2 小时自动探测一次，站点掉线自动标记。</p>' +
      '<p class="upd">最后更新 <b id="lastUpd">—</b>' +
      '<span class="stale" id="staleTip"></span></p></header>';

    html += '<div class="bar">' +
      '<input id="q" type="search" placeholder="搜索站点名称…" autocomplete="off">' +
      '<label class="chk"><input type="checkbox" id="faultOnly">只看故障</label>' +
      '<button id="dark" type="button">暗色</button>' +
      '</div>';

    html += '<div class="stats"><div class="stat"><span>' + data.length + '</span>监控总数</div>' +
      '<div class="stat ok"><span>' + ok.length + '</span>正常</div>' +
      '<div class="stat bad"><span>' + bad.length + '</span>故障</div>' +
      (unk.length ? '<div class="stat unk"><span>' + unk.length + '</span>待初始化</div>' : '') +
      '</div>';

    // 实时状态（正常）在上
    html += '<h2 class="sec">实时状态（' + ok.length + ' 个正常）</h2>';
    if (ok.length) {
      var third = Math.ceil(ok.length / 3);
      for (var g = 0; g < 3; g++) {
        var start = g * third, end = Math.min(start + third, ok.length);
        if (start >= ok.length) break;
        html += '<div class="grp">第 ' + (g + 1) + ' 组</div>';
        for (var i = start; i < end; i++) html += card(ok[i]);
      }
    } else {
      html += '<div class="empty">暂无正常站点</div>';
    }

    // 待初始化放在中间（它们既不是正常也不是故障）
    if (unk.length) {
      html += '<h2 class="sec unk-h">待初始化（' + unk.length + ' 个站点尚无探测数据）</h2>';
      unk.forEach(function (s) { html += card(s); });
    }

    // 活跃事件严格放在最下面
    if (bad.length) {
      html += '<h2 class="sec bad-h">活跃事件（' + bad.length + ' 个站点故障）</h2>';
      bad.forEach(function (s) { html += card(s); });
    }

    html += '<footer class="ft">数据由 Uptime 每 2 小时自动探测 · 页面构建于 <span id="builtAt"></span></footer>';

    document.getElementById("app").innerHTML = html;
    if (builtAt) document.getElementById("builtAt").textContent = builtAt;

    // 最后更新 = 最近一次真实探测时间；2 小时一轮，超过 4 小时没新数据就算异常
    var lu = document.getElementById("lastUpd");
    var tip = document.getElementById("staleTip");
    var txt = beijing(lastProbe);
    if (txt) {
      lu.textContent = txt + "（北京时间）";
      var hours = (Date.now() - Date.parse(lastProbe)) / 3600000;
      if (hours >= 4) {
        tip.textContent = hours >= 24
          ? "数据已 " + Math.floor(hours / 24) + " 天未更新"
          : "数据已 " + Math.floor(hours) + " 小时未更新";
        tip.className = "stale on" + (hours >= 12 ? " bad" : "");
      }
    } else {
      lu.textContent = "暂无探测数据";
    }

    var q = document.getElementById("q");
    var faultOnly = document.getElementById("faultOnly");

    function applyFilter() {
      var kw = q.value.trim().toLowerCase();
      var filtering = !!kw || faultOnly.checked;
      var cards = document.querySelectorAll(".card");
      for (var i = 0; i < cards.length; i++) {
        var el = cards[i];
        var nameOk = !kw || el.getAttribute("data-name").toLowerCase().indexOf(kw) !== -1;
        var faultOk = !faultOnly.checked || el.getAttribute("data-fault") === "1";
        el.style.display = nameOk && faultOk ? "" : "none";
      }
      // 过滤时收起"第 N 组"分组标签，但保留节标题，避免结果裸奔
      var groups = document.querySelectorAll(".grp");
      for (var j = 0; j < groups.length; j++) groups[j].style.display = filtering ? "none" : "";
      // 某一节下面一张卡都不剩时，标题也一起隐藏
      var secs = document.querySelectorAll(".sec");
      for (var k = 0; k < secs.length; k++) {
        var sec = secs[k], hasVisible = false, n = sec.nextElementSibling;
        while (n && !(n.classList && n.classList.contains("sec"))) {
          if (n.classList && n.classList.contains("card") && n.style.display !== "none") { hasVisible = true; break; }
          n = n.nextElementSibling;
        }
        sec.style.display = hasVisible ? "" : "none";
      }
    }

    q.addEventListener("input", applyFilter);
    faultOnly.addEventListener("change", applyFilter);

    document.getElementById("dark").addEventListener("click", function () {
      document.body.classList.toggle("dark");
      try { localStorage.setItem("darkMode", document.body.classList.contains("dark") ? "1" : "0"); } catch (e) {}
    });
    try {
      if (localStorage.getItem("darkMode") === "1") document.body.classList.add("dark");
    } catch (e) {}
  }

  // 页面内可能内嵌了一份数据快照（国内发布版），优先用它立刻出图，
  // 再向后端静默刷新；拿不到后端数据也不影响阅读。
  function useEmbedded() {
    var el = document.getElementById("embedded-data");
    if (!el) return null;
    try {
      var d = JSON.parse(el.textContent);
      if (d && d.sites && d.sites.length) return d;
    } catch (e) {}
    return null;
  }

  function load() {
    var emb = useEmbedded();
    if (emb) {
      render(emb.sites, emb.generatedAt, emb.lastProbe);
      fetch(DATA_URL + "?t=" + Date.now(), { cache: "no-store" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (payload) {
          var sites = payload && payload.sites ? payload.sites : payload;
          if (!Array.isArray(sites) || !sites.length) return;
          if (payload.generatedAt && payload.generatedAt === emb.generatedAt) return;
          render(sites, payload.generatedAt, payload.lastProbe);
        })
        .catch(function () {});
      return;
    }
    fetch(DATA_URL + "?t=" + Date.now(), { cache: "no-store" })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(function (payload) {
        var sites = payload && payload.sites ? payload.sites : payload;
        if (!Array.isArray(sites) || !sites.length) throw new Error("数据为空");
        render(sites, payload && payload.generatedAt, payload && payload.lastProbe);
      })
      .catch(function (err) {
        document.getElementById("app").innerHTML =
          '<div class="err">数据加载失败（' + esc(err.message) + '）<br>' +
          '<button id="retry" type="button">重新加载</button></div>';
        var b = document.getElementById("retry");
        if (b) b.addEventListener("click", function () { load(); });
      });
  }

  function showGate() {
    try { if (sessionStorage.getItem("authed") === "1") { load(); return; } } catch (e) {}

    var wrap = document.createElement("div");
    wrap.id = "gate";
    wrap.innerHTML =
      '<div class="box"><h2>受限访问</h2><p class="tip">请输入访问密码</p>' +
      '<input id="pw" type="password" placeholder="密码" autocomplete="off">' +
      '<p class="err" id="gerr">密码错误</p>' +
      '<button id="go" type="button">进入</button></div>';
    document.body.appendChild(wrap);
    document.body.style.overflow = "hidden";

    var inp = document.getElementById("pw");
    var btn = document.getElementById("go");
    var err = document.getElementById("gerr");
    inp.focus();

    function verify() {
      var pw = inp.value;
      if (!pw) { inp.focus(); return; }
      btn.disabled = true;
      var salt = Uint8Array.from(atob(SALT_B64), function (c) { return c.charCodeAt(0); });
      crypto.subtle.importKey("raw", new TextEncoder().encode(pw), { name: "PBKDF2" }, false, ["deriveBits"])
        .then(function (km) {
          return crypto.subtle.deriveBits(
            { name: "PBKDF2", salt: salt, iterations: 100000, hash: "SHA-256" }, km, 256);
        })
        .then(function (bits) {
          var h = btoa(String.fromCharCode.apply(null, new Uint8Array(bits)));
          if (GOOD_HASHES.indexOf(h) !== -1) {
            try { sessionStorage.setItem("authed", "1"); } catch (e) {}
            wrap.remove();
            document.body.style.overflow = "";
            load();
          } else {
            err.style.display = "block";
            inp.value = "";
            inp.disabled = false;
            btn.disabled = false;
            inp.focus();
          }
        })
        .catch(function () {
          btn.disabled = false;
          err.textContent = "验证出错，请刷新重试";
          err.style.display = "block";
        });
    }

    btn.addEventListener("click", verify);
    inp.addEventListener("keydown", function (e) { if (e.key === "Enter") verify(); });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", showGate);
  } else {
    showGate();
  }
})();
</script>
<style>
*{box-sizing:border-box}
body{margin:0;background:#f7fafc;color:#1a202c;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;line-height:1.5}
body.dark{background:#1a202c;color:#e2e8f0}
#app{max-width:860px;margin:0 auto;padding:20px 16px 40px}
.hd h1{font-size:22px;margin:0 0 6px;font-weight:800;letter-spacing:-.01em}
.hd h1 span{font-size:15px;font-weight:400;color:#718096}
body.dark .hd h1 span{color:#a0aec0}
.hd p{margin:0;font-size:13px;color:#718096}
body.dark .hd p{color:#a0aec0}
.hd .upd{margin-top:6px;font-size:12.5px;color:#718096}
.hd .upd b{color:#2d3748;font-weight:700}
body.dark .hd .upd b{color:#e2e8f0}
.stale{display:none;margin-left:6px;padding:1px 8px;border-radius:999px;font-size:11.5px;
  background:#fffff0;color:#b7791f;border:1px solid #f6e05e}
.stale.on{display:inline-block}
.stale.bad{background:#fff5f5;color:#c53030;border-color:#feb2b2}
body.dark .stale{background:#2d3748;color:#f6e05e;border-color:#4a5568}
.bar{position:sticky;top:0;z-index:10;display:flex;gap:8px;align-items:center;flex-wrap:wrap;background:#fff;padding:10px;border-radius:12px;box-shadow:0 2px 10px rgba(0,0,0,.06);margin:16px 0}
body.dark .bar{background:#2d3748;box-shadow:none}
.bar input[type=search]{flex:1;min-width:130px;padding:9px 12px;border:1px solid #e2e8f0;border-radius:9px;font-size:14px;outline:none;background:#fff;color:#1a202c}
body.dark .bar input[type=search]{background:#1a202c;border-color:#4a5568;color:#e2e8f0}
.chk{display:flex;align-items:center;gap:5px;font-size:13px;white-space:nowrap;cursor:pointer;user-select:none}
#dark{padding:9px 14px;border:1px solid #e2e8f0;border-radius:9px;background:#fff;font-size:13px;cursor:pointer;color:#1a202c}
body.dark #dark{background:#1a202c;border-color:#4a5568;color:#e2e8f0}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(96px,1fr));gap:8px;margin-bottom:8px}
.stat{background:#fff;border-radius:10px;padding:10px 12px;font-size:12px;color:#718096;box-shadow:0 1px 4px rgba(0,0,0,.05)}
body.dark .stat{background:#2d3748;color:#a0aec0}
.stat span{display:block;font-size:19px;font-weight:800;color:#1a202c}
body.dark .stat span{color:#e2e8f0}
.stat.ok span{color:#276749}.stat.bad span{color:#c53030}.stat.unk span{color:#718096}
.sec{font-size:16px;font-weight:800;margin:24px 0 10px}
.sec.bad-h{color:#c53030}.sec.unk-h{color:#718096}
.grp{font-size:13px;font-weight:700;margin:14px 0 8px;padding:6px 12px;background:#3182ce;color:#fff;border-radius:8px}
.card{background:#fff;border-radius:0 10px 10px 0;border-left:4px solid #38a169;padding:12px 14px;margin-bottom:8px;box-shadow:0 1px 4px rgba(0,0,0,.05)}
body.dark .card{background:#2d3748}
.row{display:flex;align-items:center;justify-content:space-between;gap:8px}
.site{font-weight:700;font-size:15px;color:inherit;text-decoration:none;word-break:break-all}
.site:hover{text-decoration:underline}
.badge{font-size:11px;padding:2px 8px;border-radius:20px;white-space:nowrap;font-weight:700}
.meta{font-size:12.5px;color:#718096;margin-top:5px}
body.dark .meta{color:#a0aec0}
.meta b{color:#2d3748;font-weight:700}
body.dark .meta b{color:#e2e8f0}
.sep{margin:0 6px;opacity:.5}
.empty,.err{text-align:center;padding:40px 10px;color:#718096;font-size:14px}
.err button{margin-top:12px;padding:8px 16px;border:1px solid #e2e8f0;border-radius:8px;background:#fff;cursor:pointer}
.ft{text-align:center;font-size:12px;color:#a0aec0;margin-top:32px}
#gate{position:fixed;inset:0;z-index:9999;background:#f5f6f8;display:flex;align-items:center;justify-content:center;padding:20px}
#gate .box{background:#fff;padding:30px;border-radius:14px;box-shadow:0 10px 40px rgba(0,0,0,.12);width:100%;max-width:300px}
#gate h2{margin:0 0 6px;font-size:19px}
#gate .tip{margin:0 0 18px;font-size:13px;color:#888}
#gate input[type=password]{width:100%;padding:11px 12px;border:1px solid #ddd;border-radius:9px;font-size:15px;outline:none}
#gate .err{color:#e53e3e;font-size:12.5px;margin:8px 0 0;display:none}
#gate button{width:100%;margin-top:16px;padding:11px;background:#3182ce;color:#fff;border:none;border-radius:9px;font-size:15px;cursor:pointer}
#gate button:disabled{opacity:.6;cursor:default}
@media (max-width:420px){.hd h1{font-size:19px}.stats{grid-template-columns:repeat(3,1fr)}}
</style>
</head>
<body>
<div id="app"><div class="empty">加载中…</div></div>
</body>
</html>
"""


def build_html(rows):
    html = (HTML_TEMPLATE
            .replace("__HASHES__", json.dumps(GOOD_HASHES))
            .replace("__SALT__", SALT_B64))
    return html


def main():
    repo_root = sys.argv[1] if len(sys.argv) > 1 else "."
    out_dir = sys.argv[2] if len(sys.argv) > 2 else "gh-pages"

    rows = build_data(repo_root)

    os.makedirs(out_dir, exist_ok=True)

    gen_at = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M (北京时间)")

    with open(os.path.join(out_dir, "api-data.json"), "w", encoding="utf-8") as f:
        json.dump(
            {"generatedAt": gen_at, "lastProbe": latest_probe(repo_root), "sites": rows},
            f,
            ensure_ascii=False,
            separators=(",", ":"),
        )

    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(build_html(rows))

    # 清理 Upptime 旧 Sapper 产物，避免残留 Service Worker / 旧 SPA 干扰
    for stale in ("service-worker.js", "service-worker-index.html"):
        p = os.path.join(out_dir, stale)
        if os.path.isfile(p):
            os.remove(p)
            print(f"已移除旧文件 {stale}")

    ready = sum(1 for r in rows if r["uptime_day"] is not None)
    down = sum(1 for r in rows
               if r["uptime_day"] is not None
               and (r["status"] == "down" if r["status"] else r["uptime_day"] < 100))
    print(f"站点 {len(rows)} 个｜有探测数据 {ready}｜故障 {down}｜输出 {out_dir}/api-data.json + index.html")


if __name__ == "__main__":
    main()
