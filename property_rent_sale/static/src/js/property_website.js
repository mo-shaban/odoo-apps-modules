/* Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details. */
(function () {
    "use strict";

    var KEY = "prsFavorites";

    function readFavs() {
        try {
            return JSON.parse(window.localStorage.getItem(KEY) || "[]");
        } catch (e) {
            return [];
        }
    }

    function writeFavs(list) {
        try {
            window.localStorage.setItem(KEY, JSON.stringify(list));
        } catch (e) { /* storage unavailable: favourites simply do not persist */ }
    }

    function refreshFavs() {
        var favs = readFavs();
        document.querySelectorAll("[data-fav-id]").forEach(function (btn) {
            var saved = favs.indexOf(String(btn.getAttribute("data-fav-id"))) !== -1;
            btn.classList.toggle("is-saved", saved);
            btn.setAttribute("aria-pressed", saved ? "true" : "false");
            if (btn.classList.contains("prs-fav-detail")) {
                var label = btn.querySelector("span");
                if (label) { label.textContent = saved ? "Saved" : "Save"; }
            }
        });
        var counter = document.getElementById("prs-saved-count");
        if (counter) {
            counter.textContent = favs.length ? "· " + favs.length + " saved" : "";
        }
    }

    function onFavClick(event) {
        var btn = event.target.closest("[data-fav-id]");
        if (!btn) { return; }
        event.preventDefault();
        event.stopPropagation();
        var id = String(btn.getAttribute("data-fav-id"));
        var favs = readFavs();
        var index = favs.indexOf(id);
        if (index === -1) { favs.push(id); } else { favs.splice(index, 1); }
        writeFavs(favs);
        refreshFavs();
    }

    function onThumbClick(event) {
        var thumb = event.target.closest(".prs-thumb");
        if (!thumb) { return; }
        var main = document.getElementById("prs-main-photo");
        if (main) { main.setAttribute("src", thumb.getAttribute("data-src")); }
        document.querySelectorAll(".prs-thumb").forEach(function (t) { t.classList.remove("active"); });
        thumb.classList.add("active");
    }

    function money(value) {
        return value.toLocaleString(undefined, { maximumFractionDigits: 0 });
    }

    function setupMortgage() {
        var box = document.getElementById("prs-mortgage");
        if (!box) { return; }
        var price = parseFloat(box.getAttribute("data-price")) || 0;
        var out = document.getElementById("prs-mort-monthly");
        function calc() {
            var down = parseFloat(box.querySelector('[data-mort="down"]').value) || 0;
            var years = parseFloat(box.querySelector('[data-mort="years"]').value) || 0;
            var rate = parseFloat(box.querySelector('[data-mort="rate"]').value) || 0;
            var loan = price * (1 - Math.min(Math.max(down, 0), 100) / 100);
            var n = Math.max(years, 1) * 12;
            var r = rate / 100 / 12;
            var monthly = r === 0 ? loan / n : loan * r / (1 - Math.pow(1 + r, -n));
            out.textContent = isFinite(monthly) && monthly > 0 ? money(monthly) : "—";
        }
        box.querySelectorAll("input").forEach(function (input) {
            input.addEventListener("input", calc);
        });
        calc();
    }

    function setupShare() {
        var btn = document.getElementById("prs-share");
        if (!btn || !navigator.clipboard) { return; }
        btn.addEventListener("click", function () {
            navigator.clipboard.writeText(window.location.href).then(function () {
                var label = btn.querySelector("span");
                if (label) {
                    label.textContent = "Link copied";
                    setTimeout(function () { label.textContent = "Share"; }, 1800);
                }
            });
        });
    }

    function setupAutosubmit() {
        document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
            el.addEventListener("change", function () {
                if (el.form) { el.form.submit(); }
            });
        });
    }

    function init() {
        refreshFavs();
        document.addEventListener("click", onFavClick);
        document.addEventListener("click", onThumbClick);
        setupMortgage();
        setupShare();
        setupAutosubmit();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
