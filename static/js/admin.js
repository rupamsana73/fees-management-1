document.addEventListener("DOMContentLoaded", () => {
    const sidebar = document.querySelector("[data-sidebar]");
    const backdrop = document.querySelector("[data-sidebar-backdrop]");
    const toggle = document.querySelector("[data-sidebar-toggle]");
    const collapseToggle = document.querySelector("[data-sidebar-collapse]");
    const progress = document.createElement("div");
    progress.className = "nav-progress";
    progress.setAttribute("aria-hidden", "true");
    document.body.appendChild(progress);

    const closeSidebar = () => {
        sidebar?.classList.remove("is-open");
        backdrop?.classList.remove("is-visible");
        toggle?.setAttribute("aria-expanded", "false");
    };
    const openSidebar = () => {
        sidebar?.classList.add("is-open");
        backdrop?.classList.add("is-visible");
        toggle?.setAttribute("aria-expanded", "true");
        sidebar?.querySelector("a, button")?.focus();
    };

    toggle?.setAttribute("aria-expanded", "false");
    toggle?.addEventListener("click", () => {
        if (sidebar?.classList.contains("is-open")) closeSidebar();
        else openSidebar();
    });
    backdrop?.addEventListener("click", closeSidebar);
    document.addEventListener("click", (event) => {
        document.querySelectorAll(".profile-menu[open]").forEach((menu) => {
            if (!menu.contains(event.target)) menu.removeAttribute("open");
        });
    });
    const setCollapsed = (collapsed) => {
        document.body.classList.toggle("sidebar-collapsed", collapsed);
        collapseToggle?.setAttribute("aria-expanded", String(!collapsed));
        collapseToggle?.setAttribute("aria-label", collapsed ? "Expand navigation" : "Collapse navigation");
        document.querySelectorAll(".sidebar-link").forEach((link) => {
            if (collapsed) {
                const label = link.querySelector("span")?.textContent.trim() || "Navigation item";
                link.title = label;
                link.setAttribute("aria-label", label);
            } else {
                link.removeAttribute("title");
                link.removeAttribute("aria-label");
            }
        });
    };
    if (collapseToggle) {
        try {
            setCollapsed(window.localStorage.getItem("feeflow-sidebar-collapsed") === "true");
        } catch (error) {
            console.warn("FeeFlow could not read the sidebar preference.", error);
        }
        collapseToggle.addEventListener("click", () => {
            const collapsed = !document.body.classList.contains("sidebar-collapsed");
            setCollapsed(collapsed);
            try {
                window.localStorage.setItem("feeflow-sidebar-collapsed", String(collapsed));
            } catch (error) {
                console.warn("FeeFlow could not save the sidebar preference.", error);
            }
        });
    }
    sidebar?.querySelectorAll("a").forEach((link) => link.addEventListener("click", () => {
        if (window.matchMedia("(max-width: 780px)").matches) closeSidebar();
    }));
    document.addEventListener("keydown", (event) => {
        if (event.key !== "Escape") return;
        closeSidebar();
        document.querySelectorAll(".profile-menu[open]").forEach((menu) => {
            menu.removeAttribute("open");
            menu.querySelector("summary")?.focus();
        });
    });

    document.querySelectorAll("a[href]").forEach((link) => {
        link.addEventListener("click", (event) => {
            if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
                link.target || link.hasAttribute("download")) return;
            const target = new URL(link.href, window.location.href);
            if (target.origin !== window.location.origin || target.href === window.location.href ||
                target.pathname.includes("/export/") || target.pathname.endsWith("/pdf/")) return;
            progress.classList.remove("is-complete");
            progress.classList.add("is-loading");
        });
    });
    window.addEventListener("pageshow", () => {
        progress.classList.remove("is-loading");
        progress.classList.add("is-complete");
    });

    document.querySelectorAll("form").forEach((form) => {
        if (form.matches("[data-auth-form], [data-create-student], [data-resend-form]")) return;
        form.addEventListener("submit", (event) => {
            if (form.dataset.submitting === "true") {
                event.preventDefault();
                return;
            }
            form.dataset.submitting = "true";
            form.querySelectorAll('button[type="submit"], input[type="submit"]').forEach((button) => {
                if (button.disabled) return;
                button.dataset.originalLabel = button.textContent || button.value || "";
                button.disabled = true;
                button.setAttribute("aria-busy", "true");
                if (button instanceof HTMLInputElement) button.value = button.dataset.loadingText || "Working...";
                else button.textContent = button.dataset.loadingText || "Working...";
            });
        });
    });
    window.addEventListener("pageshow", () => {
        document.querySelectorAll('form[data-submitting="true"]').forEach((form) => {
            delete form.dataset.submitting;
            form.querySelectorAll('button[aria-busy="true"], input[aria-busy="true"]').forEach((button) => {
                button.disabled = false;
                button.removeAttribute("aria-busy");
                if (button instanceof HTMLInputElement) button.value = button.dataset.originalLabel;
                else if (button.dataset.originalLabel) button.textContent = button.dataset.originalLabel;
            });
        });
    });

    const searchInput = document.querySelector("[data-table-search]");
    const tableRows = [...document.querySelectorAll("[data-student-row]")];
    searchInput?.addEventListener("input", () => {
        const query = searchInput.value.trim().toLowerCase();
        tableRows.forEach((row) => {
            row.hidden = !row.textContent.toLowerCase().includes(query);
        });
    });

    const byId = id => document.getElementById(id);
    const keyFor = (year, month) => year + "-" + String(month).padStart(2, "0");
    const prior = byId("prior-dues");
    if (prior) {
        const existing = new Set(JSON.parse(byId("existing-prior").textContent));
        const all = byId("all-prior");
        const year = prior.elements.year;
        const boxes = [...prior.querySelectorAll('[name="months"]')];
        function resetPrior() {
            all.checked = false;
            boxes.forEach(box => {
                const key = keyFor(year.value, box.value);
                box.disabled = key >= prior.dataset.first || existing.has(key);
                box.checked = false;
            });
            all.disabled = boxes.every(box => box.disabled);
        }
        all.onchange = () => boxes.forEach(box => box.checked = !box.disabled && all.checked);
        boxes.forEach(box => box.onchange = () => all.checked = boxes.every(b => b.disabled || b.checked));
        year.onchange = resetPrior;
        resetPrior();
    }

    const payment = byId("monthly-payment");
    if (payment) {
        const accounts = JSON.parse(byId("paid-months").textContent);
        const student = byId("id_student"), year = byId("id_year"), month = byId("id_month");
        const options = [...student.options], months = [...month.options];
        const extraYear = byId("extra-year"), extras = new Set();
        extraYear.innerHTML = year.innerHTML;
        const paise = value => Math.round(Number(value || 0) * 100);
        const money = value => "₹" + (value / 100).toFixed(2);
        function info(key) {
            const account = accounts[student.value];
            const row = account?.months[key];
            const future = key > payment.dataset.today;
            const amount = paise(row ? row.amount : future ? student.selectedOptions[0]?.dataset.fee : account?.historyFee);
            const status = !account ? "" : row?.paid ? "Paid" :
                future && key < account.start ? "Before admission" :
                !amount ? "Set fee" : future ? "Advance" : row ? "Unpaid" : "Earlier";
            return {key, amount, status, enabled: ["Unpaid", "Earlier", "Advance"].includes(status)};
        }
        function refresh() {
            const first = month.selectedIndex < 0 ? "" : keyFor(year.value, month.selectedIndex + 1);
            extras.delete(first);
            const selected = first ? [first, ...extras].sort().map(info) : [];
            const available = months.map((_, i) => info(keyFor(extraYear.value, i+1)));
            const dues = available.filter(r => r.status === "Unpaid" && r.key !== first);
            const every = dues.every(r => extras.has(r.key));
            const all = byId("all-unpaid");
            all.disabled = !dues.length;
            all.textContent = every && dues.length ? "Clear additional unpaid" : "Select all unpaid";
            all.onclick = () => {
                dues.forEach(r => every ? extras.delete(r.key) : extras.add(r.key));
                refresh();
            };
            const grid = byId("extra-months");
            grid.replaceChildren();
            available.forEach((r, i) => {
                const label = document.createElement("label");
                const box = document.createElement("input");
                box.type = "checkbox";
                box.disabled = !r.enabled || r.key === first;
                box.checked = r.key === first || extras.has(r.key);
                box.onchange = () => {
                    if (box.checked) extras.add(r.key);
                    else extras.delete(r.key);
                    refresh();
                    grid.children[i].firstChild.focus({preventScroll:true});
                };
                label.append(box, months[i].value.slice(0,3) + " · " + (r.key === first ? "First" : r.status));
                grid.append(label);
            });
            const chosen = byId("chosen-months"), fields = byId("extra-fields");
            chosen.replaceChildren();
            fields.replaceChildren();
            let total = 0, settled = 0;
            selected.forEach(r => {
                total += r.amount;
                if (r.status === "Unpaid") settled += r.amount;
                const item = document.createElement(r.key === first ? "span" : "button");
                item.textContent = months[Number(r.key.slice(-2))-1].value.slice(0,3) + " " + r.key.slice(0,4) + " · " + money(r.amount);
                if (r.key !== first) {
                    fields.append(Object.assign(document.createElement("input"), {type:"hidden", name:"extra_month", value:r.key}));
                    item.type = "button";
                    item.textContent += " ×";
                    item.onclick = () => { extras.delete(r.key); refresh(); };
                }
                chosen.append(item);
            });
            const advance = selected.some(r => r.status === "Advance");
            byId("advance-warning").hidden = !advance;
            payment.elements.confirm_advance.required = advance;
            payment.elements.confirm_advance.checked = false;
            const history = selected.some(r => r.status === "Earlier");
            byId("history-warning").hidden = !history;
            payment.elements.confirm_history.required = history;
            payment.elements.confirm_history.checked = false;
            byId("batch").hidden = !first;
            byId("id_amount_paid").value = first ? (total / 100).toFixed(2) : "";
            payment.querySelector("[data-pending-preview]").textContent = student.value ?
                money(paise(student.selectedOptions[0].dataset.pending) - settled) : "—";
            byId("fee-state").textContent = !student.value ? "Select a student" : !first ?
                months.some(option => !option.disabled) ? "Choose a month from the list." :
                "No available months. Check the fee or change year." :
                selected.length + (selected.length === 1 ? " month" : " months") + " selected";
            if (selected.length > 120) byId("fee-state").textContent = "Choose at most 120 months.";
            byId("record-fee").disabled = !first || selected.length > 120;
        }
        function resetMonths(keepMonth) {
            const edit = byId("edit-plan");
            edit.hidden = !student.value;
            edit.href = student.selectedOptions[0]?.dataset.edit || "";
            const ledger = byId("ledger-link");
            ledger.hidden = !student.value;
            ledger.href = student.selectedOptions[0]?.dataset.ledger || "";
            const periods = Object.values(accounts[student.value]?.months || {});
            const paid = periods.filter(r => r.paid).length;
            byId("month-summary").textContent = student.value ?
                paid + " months paid · " + (periods.length - paid) + " months unpaid · " +
                money(paise(student.selectedOptions[0].dataset.pending)) + " outstanding" : "";
            const previous = month.selectedIndex;
            const rows = months.map((option, i) => {
                const r = info(keyFor(year.value, i+1));
                option.disabled = !r.enabled;
                option.textContent = option.value + (r.status ? " · " + r.status : "");
                return r;
            });
            const retry = keepMonth && byId("payment-errors");
            let index = keepMonth && rows[previous]?.enabled ? previous : rows.findIndex(r => r.status === "Unpaid");
            if (index < 0) index = rows.findIndex(r => r.status === "Earlier");
            if (index < 0 && year.value > payment.dataset.today.slice(0, 4)) index = rows.findIndex(r => r.enabled);
            if (retry && !rows[previous]?.enabled) index = -1;
            month.selectedIndex = index;
            extraYear.value = year.value;
            extras.clear();
            if (retry) {
                for (const key of JSON.parse(byId("retry-months").textContent)) {
                    if (/^\d{4}-(0[1-9]|1[0-2])$/.test(key) && key >= "2000-01" && key.slice(0,4) <= year.options[0].value && info(key).enabled) extras.add(key);
                }
            }
            refresh();
        }
        byId("find-student").oninput = event => {
            const term = event.target.value.trim().toLowerCase();
            const matches = options.slice(1).filter(o => o.textContent.toLowerCase().includes(term));
            student.replaceChildren(options[0], ...matches);
            student.selectedIndex = matches.length === 1 ? 1 : 0;
            resetMonths(false);
        };
        student.onchange = year.onchange = () => resetMonths(false);
        month.onchange = extraYear.onchange = refresh;
        resetMonths(true);
        window.addEventListener("pageshow", event => { if (event.persisted) resetMonths(true); });
    }

    document.querySelectorAll("[data-sort-table]").forEach((table) => {
        const headers = [...table.querySelectorAll("th[data-sort-key]")];
        headers.forEach((header) => {
            header.setAttribute("aria-sort", "none");
            header.tabIndex = 0;
            header.addEventListener("click", () => {
                const index = headers.indexOf(header);
                const ascending = header.dataset.sortDirection !== "asc";
                const direction = ascending ? 1 : -1;
                headers.forEach((item) => {
                    item.dataset.sortDirection = "";
                    item.setAttribute("aria-sort", "none");
                });
                header.dataset.sortDirection = ascending ? "asc" : "desc";
                header.setAttribute("aria-sort", ascending ? "ascending" : "descending");
                const body = table.tBodies[0];
                [...body.rows].sort((a, b) => {
                    const first = a.cells[index]?.dataset.sortValue || a.cells[index]?.textContent.trim() || "";
                    const second = b.cells[index]?.dataset.sortValue || b.cells[index]?.textContent.trim() || "";
                    const numericFirst = Number(first);
                    const numericSecond = Number(second);
                    if (first !== "" && second !== "" && !Number.isNaN(numericFirst) && !Number.isNaN(numericSecond)) {
                        return (numericFirst - numericSecond) * direction;
                    }
                    return first.localeCompare(second) * direction;
                }).forEach((row) => body.appendChild(row));
            });
            header.addEventListener("keydown", (event) => {
                if (event.key !== "Enter" && event.key !== " ") return;
                event.preventDefault();
                header.click();
            });
        });
    });

    const chartColors = () => {
        const style = getComputedStyle(document.documentElement);
        return {
            indigo: style.getPropertyValue("--indigo").trim() || "#5556d9",
            teal: style.getPropertyValue("--teal").trim() || "#0e9f86",
            muted: style.getPropertyValue("--muted").trim() || "#69758b",
            line: style.getPropertyValue("--line").trim() || "#e6e9f1",
        };
    };
    const chartCanvas = document.getElementById("collectionChart");
    if (chartCanvas && window.Chart) {
        const labelsElement = document.getElementById("month-labels");
        const valuesElement = document.getElementById("month-values");
        const labels = labelsElement ? JSON.parse(labelsElement.textContent) : [];
        const values = valuesElement ? JSON.parse(valuesElement.textContent).map(Number) : [];
        const colors = chartColors();
        new Chart(chartCanvas, {
            type: "bar",
            data: { labels, datasets: [{ data: values, backgroundColor: colors.indigo, borderRadius: 7, maxBarThickness: 38 }] },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false }, tooltip: { displayColors: false, padding: 11, cornerRadius: 9 } },
                scales: {
                    x: { grid: { display: false }, ticks: { color: colors.muted, font: { family: "Inter" } } },
                    y: { beginAtZero: true, grid: { color: colors.line }, ticks: { color: colors.muted, callback: (value) => value.toLocaleString() } },
                },
            },
        });
    }
});
