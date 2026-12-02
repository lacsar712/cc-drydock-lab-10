(function () {
  "use strict";
  var PAGE = "seaworth_cert.js";
  var UI = window.DrydockUI;
  var shipFilter = "";

  function query() {
    return shipFilter ? "?ship_id=" + encodeURIComponent(shipFilter) : "";
  }

  function loadRows() {
    return UI.apiGet("/api/certificates" + query()).then(function (payload) {
      var items = payload.items || [];
      if (payload.alerts && payload.alerts.length) {
        console.info(PAGE, "alerts", payload.alerts.length);
      }
      return items;
    });
  }

  function loadOverview() {
    var panel = document.getElementById("overview-panel");
    if (!shipFilter) {
      if (panel) { panel.classList.add("hidden"); }
      return Promise.resolve(null);
    }
    return UI.apiGet("/api/certificates/overview" + query()).then(function (overview) {
      if (!panel) { return overview; }
      panel.classList.remove("hidden");
      UI.renderQuotaBar("quota-bar", overview);
      UI.renderTrackList(
        "valid-track",
        [
          { key: "cert_no", label: "有效证号" },
          { key: "status", label: "状态" },
          { key: "issued_at", label: "签发时间" },
        ],
        overview.valid_certs,
        "本船暂无有效证"
      );
      UI.renderTrackList(
        "shadow-track",
        [
          { key: "cert_no", label: "作废证号" },
          { key: "status", label: "状态" },
          { key: "void_reason", label: "作废原因" },
        ],
        overview.void_certs,
        "本船暂无作废旁影"
      );
      return overview;
    });
  }

  function render() {
    Promise.all([loadRows(), loadOverview()]).then(function (results) {
      UI.renderTable("data-table", [
        { key: 'cert_no', label: '证号' },
        { key: 'ship_name', label: '船名' },
        { key: 'status', label: '状态' },
        { key: 'issued_at', label: '签发时间' },
        { key: 'remarks', label: '备注' },
      ], results[0] || []);
    }).catch(function (err) {
      UI.flash(err.message || "加载失败", true);
    });
  }

  function buildShipFilter() {
    var host = document.getElementById("form-fields");
    if (!host) { return; }
    var lbl = document.createElement("label");
    lbl.textContent = "查询船舶ID ";
    var input = document.createElement("input");
    input.type = "number";
    input.name = "filter_ship_id";
    input.dataset.filter = "ship_id";
    lbl.appendChild(input);
    host.appendChild(lbl);
    input.addEventListener("change", function () {
      shipFilter = input.value ? String(input.value) : "";
      render();
    });
  }

  function buildForm() {
    var host = document.getElementById("form-fields");
    if (!host) { return; }
    host.innerHTML = "";
    buildShipFilter();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "船舶ID ";
      var input = document.createElement("input");
      input.type = "number";
      input.name = "ship_id";
      input.dataset.key = "ship_id";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "草案证号 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "cert_no";
      input.dataset.key = "cert_no";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "备注 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "remarks";
      input.dataset.key = "remarks";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "作废证号（联剔） ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "void_cert_no";
      input.dataset.void = "cert_no";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
  }

  function readForm() {
    var data = {};
    document.querySelectorAll("[data-key]").forEach(function (node) {
      var key = node.dataset.key;
      if (node.type === "number") {
        data[key] = Number(node.value);
      } else {
        data[key] = node.value;
      }
    });
    return data;
  }

  function readVoid() {
    var node = document.querySelector("[data-void]");
    var body = readForm();
    return {
      ship_id: body.ship_id,
      cert_no: node ? node.value : "",
      reason: "适航页联剔作废",
    };
  }

  document.getElementById("action-form").addEventListener("submit", function (ev) {
    ev.preventDefault();
    var voidNode = document.querySelector("[data-void]");
    var isVoid = voidNode && voidNode.value;
    var req = isVoid
      ? UI.apiPost("/api/certificates/void", readVoid())
      : UI.apiPost("/api/certificates/draft", readForm());
    req.then(function () {
      UI.flash(isVoid ? "已联剔作废，旁影单列" : "已写入坞检库", false);
      render();
    }).catch(function (err) {
      UI.flash(err.message, true);
    });
  });

  document.addEventListener('DOMContentLoaded', function () {
    buildForm();
    render();
  });
})();
