(function () {
  "use strict";

  var NAV = [
    { href: "/ships", label: "船名册" },
    { href: "/dock-intake", label: "进坞申请" },
    { href: "/hull-thickness", label: "船体测厚" },
    { href: "/defect-grading", label: "缺陷分级" },
    { href: "/repair-orders", label: "修复工单" },
    { href: "/seaworth-cert", label: "适航放行证" },
    { href: "/detention-vault", label: "扣留匣" },
    { href: "/exit-survey", label: "出坞贯验" },
  ];

  function currentPath() {
    return window.location.pathname.replace(/\/$/, "") || "/ships";
  }

  function buildRail(activeHref) {
    var ul = document.createElement("ul");
    ul.className = "rail-list";
    NAV.forEach(function (item) {
      var li = document.createElement("li");
      var a = document.createElement("a");
      a.href = item.href;
      a.textContent = item.label;
      if (item.href === activeHref) {
        a.classList.add("active");
      }
      li.appendChild(a);
      ul.appendChild(li);
    });
    var aside = document.getElementById("rail-nav");
    if (aside) {
      aside.innerHTML = "";
      var brand = document.createElement("div");
      brand.className = "rail-brand";
      brand.innerHTML = "<span>坞检台</span><small>steel-blue rail</small>";
      aside.appendChild(brand);
      aside.appendChild(ul);
      var foot = document.createElement("div");
      foot.className = "rail-foot";
      foot.innerHTML = '<a href="/logout">退出登录</a>';
      aside.appendChild(foot);
    }
  }

  function apiGet(url) {
    return fetch(url, { credentials: "same-origin" }).then(function (res) {
      if (!res.ok) {
        throw new Error("请求失败 " + res.status);
      }
      return res.json();
    });
  }

  function apiPost(url, body) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }).then(function (res) {
      return res.json().then(function (data) {
        if (!res.ok) {
          var msg = (data && data.error) || "写入被拒绝";
          throw new Error(msg);
        }
        return data;
      });
    });
  }

  function statusPill(text) {
    var span = document.createElement("span");
    span.className = "pill";
    span.textContent = text || "";
    return span;
  }

  function renderTable(targetId, columns, rows) {
    var host = document.getElementById(targetId);
    if (!host) {
      return;
    }
    var table = document.createElement("table");
    table.className = "data-table";
    var thead = document.createElement("thead");
    var hr = document.createElement("tr");
    columns.forEach(function (col) {
      var th = document.createElement("th");
      th.textContent = col.label;
      hr.appendChild(th);
    });
    thead.appendChild(hr);
    table.appendChild(thead);
    var tbody = document.createElement("tbody");
    rows.forEach(function (row) {
      var tr = document.createElement("tr");
      columns.forEach(function (col) {
        var td = document.createElement("td");
        var val = row[col.key];
        if (col.render) {
          td.appendChild(col.render(val, row));
        } else {
          td.textContent = val == null ? "" : String(val);
        }
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    host.innerHTML = "";
    host.appendChild(table);
  }

  function renderQuotaBar(targetId, overview) {
    var host = document.getElementById(targetId);
    if (!host) {
      return;
    }
    var quota = Number(overview.quota || 0);
    var used = Number(overview.quota_used || 0);
    var remaining = Number(overview.quota_remaining || 0);
    var pct = quota > 0 ? Math.min(100, Math.round((used / quota) * 100)) : 0;
    host.innerHTML = "";
    var label = document.createElement("div");
    label.className = "quota-label";
    label.textContent =
      "有效额度 " + used + " / " + quota + "（余 " + remaining + "）· 旁影 " +
      Number(overview.shadow_count || 0) + " · 双计 " + Number(overview.double_count || 0);
    var track = document.createElement("div");
    track.className = "quota-track";
    var fill = document.createElement("div");
    fill.className = "quota-fill";
    fill.style.width = pct + "%";
    track.appendChild(fill);
    host.appendChild(label);
    host.appendChild(track);
  }

  function renderTrackList(targetId, columns, rows, emptyText) {
    var host = document.getElementById(targetId);
    if (!host) {
      return;
    }
    if (!rows || !rows.length) {
      host.innerHTML = '<p class="track-empty">' + (emptyText || "无记录") + "</p>";
      return;
    }
    renderTable(targetId, columns, rows);
  }

  function renderCards(targetId, cards) {
    var host = document.getElementById(targetId);
    if (!host) {
      return;
    }
    host.innerHTML = "";
    (cards || []).forEach(function (card) {
      var box = document.createElement("div");
      box.className = "overview-card";
      box.setAttribute("data-ship-id", String(card.ship_id));
      var title = document.createElement("h3");
      title.textContent = (card.ship_name || "") + " · " + (card.imo_code || "");
      var status = document.createElement("p");
      status.className = "card-status";
      status.textContent = "坞修状态：" + (card.dock_status || "");
      var quota = document.createElement("p");
      quota.className = "card-quota";
      quota.textContent =
        "有效 " + card.cert_valid_count + " / 额度 " + card.cert_quota +
        "（已用 " + card.cert_quota_used + "，余 " + card.cert_quota_remaining + "）";
      var shadow = document.createElement("p");
      shadow.className = "card-shadow";
      shadow.textContent = "作废旁影 " + card.cert_shadow_count + " · 草案 " + card.cert_draft_count;
      box.appendChild(title);
      box.appendChild(status);
      box.appendChild(quota);
      box.appendChild(shadow);
      host.appendChild(box);
    });
  }

  function flash(msg, isErr) {
    var bar = document.getElementById("flash-bar");
    if (!bar) {
      return;
    }
    bar.textContent = msg;
    bar.className = "flash-bar " + (isErr ? "flash-err" : "flash-ok");
    bar.classList.remove("hidden");
    window.setTimeout(function () {
      bar.classList.add("hidden");
    }, 4200);
  }

  function loadSessionBanner() {
    fetch("/session-info", { credentials: "same-origin" })
      .then(function (res) {
        return res.text();
      })
      .then(function (text) {
        var el = document.getElementById("session-banner");
        if (el) {
          el.textContent = text;
        }
      })
      .catch(function () {});
  }

  function bindWriteGuard() {
    var banner = document.getElementById("session-banner");
    if (banner && banner.textContent.indexOf("观察只读") >= 0) {
      document.querySelectorAll("[data-write-only]").forEach(function (node) {
        node.setAttribute("disabled", "disabled");
        node.title = "观察账号只读";
      });
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    buildRail(currentPath());
    loadSessionBanner();
    window.setTimeout(bindWriteGuard, 300);
  });

  window.DrydockUI = {
    apiGet: apiGet,
    apiPost: apiPost,
    renderTable: renderTable,
    renderQuotaBar: renderQuotaBar,
    renderTrackList: renderTrackList,
    renderCards: renderCards,
    flash: flash,
    statusPill: statusPill,
    currentPath: currentPath,
  };
})();