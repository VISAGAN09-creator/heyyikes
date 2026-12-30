const sampleTransactions = [
  { merchant: "Blue Bottle Coffee", category: "Food & drink · Coffee", icon: "B", style: "food", amount: -6.75, date: "Today" },
  { merchant: "Trader Joe’s", category: "Groceries · Market", icon: "T", style: "grocery", amount: -84.32, date: "Today" },
  { merchant: "Rent · Pine Street", category: "Home · Rent", icon: "⌂", style: "home", amount: -1450, date: "Yesterday" },
  { merchant: "Acme Studio", category: "Income · Paycheck", icon: "A", style: "salary", amount: 4250, date: "Nov 21" },
  { merchant: "Clipper Transit", category: "Transport · Transit", icon: "↗", style: "transit", amount: -24, date: "Nov 20" },
  { merchant: "Sweetgreen", category: "Food & drink · Dining", icon: "S", style: "food", amount: -16.8, date: "Nov 19" },
  { merchant: "Whole Foods Market", category: "Groceries · Market", icon: "W", style: "grocery", amount: -62.41, date: "Nov 18" },
  { merchant: "Monthly interest", category: "Income · Interest", icon: "$", style: "salary", amount: 14.2, date: "Nov 17" },
];

const accounts = [8426.18, 12850, -1284.63, 24640.5];
const saved = JSON.parse(localStorage.getItem("northstar.transactions") || "null");
let transactions = Array.isArray(saved) ? saved : sampleTransactions.map(item => ({ ...item, type: item.amount > 0 ? "income" : "expense" }));
const money = value => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value);
const safe = value => String(value).replace(/[&<>"']/g, character => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);

document.getElementById("net-change").textContent = money(1186);
document.getElementById("today-label").textContent = new Intl.DateTimeFormat("en-US", { weekday: "long", month: "long", day: "numeric" }).format(new Date());
function calculate() {
  const visible = transactions.filter(item => !item.hidden && item.type !== "transfer");
  const income = visible.filter(item => item.type === "income").reduce((sum, item) => sum + Math.abs(item.amount), 0);
  const expenses = visible.filter(item => item.type === "expense").reduce((sum, item) => sum + Math.abs(item.amount), 0);
  const assets = accounts.filter(balance => balance > 0).reduce((sum, balance) => sum + balance, 0);
  const debt = -accounts.filter(balance => balance < 0).reduce((sum, balance) => sum + balance, 0);
  const values = { "net-worth": assets - debt, "income-total": income, "expense-total": expenses, "leftover-total": income - expenses, "calc-income": income, "calc-expenses": expenses, "calc-flow": income - expenses, "calc-assets": assets, "calc-debt": debt, "calc-net": assets - debt };
  for (const [id, value] of Object.entries(values)) document.getElementById(id).textContent = money(value);
  document.getElementById("budget-used").textContent = money(expenses);
  document.getElementById("budget-remaining").textContent = money(4200 - expenses);
  document.querySelector(".budget-ring").style.background = `conic-gradient(#78aa7b 0 ${Math.min(100, expenses / 4200 * 100)}%, #eef2eb 0 100%)`;
  const budgetGroups = [{ names: ["food", "grocer"], limit: 800 }, { names: ["home", "rent"], limit: 1700 }, { names: ["shopping"], limit: 450 }];
  document.querySelectorAll(".budget-line").forEach((line, index) => {
    const group = budgetGroups[index];
    const used = visible.filter(item => item.type === "expense" && group.names.some(name => item.category.toLowerCase().includes(name))).reduce((sum, item) => sum + Math.abs(item.amount), 0);
    line.querySelector(".budget-desc span").innerHTML = `${money(used)} <i>/ ${money(group.limit)}</i>`;
    line.querySelector(".progress-track span").style.width = `${Math.min(100, used / group.limit * 100)}%`;
  });
}
calculate();

const list = document.getElementById("transaction-list");
let showAll = false;
function renderTransactions() {
  list.innerHTML = transactions.slice(0, showAll ? transactions.length : 5).map(item => `
    <div class="transaction">
      <span class="merchant-icon merchant-${item.style}">${safe(item.icon)}</span>
      <div class="transaction-info"><b>${safe(item.merchant)}</b><span>${safe(item.category)}</span></div>
      <div class="transaction-amount ${item.amount > 0 ? "income-amount" : ""}">${item.amount > 0 ? "+" : "−"}${money(Math.abs(item.amount))}<small>${item.date}</small></div>
    </div>`).join("");
  document.getElementById("show-transactions").innerHTML = showAll ? "Show fewer transactions <span>↑</span>" : "Show all transactions <span>↓</span>";
}
renderTransactions();
document.getElementById("show-transactions").addEventListener("click", () => { showAll = !showAll; renderTransactions(); });
document.getElementById("transaction-form").addEventListener("submit", event => {
  event.preventDefault();
  const data = new FormData(event.currentTarget);
  const amount = Number(data.get("amount"));
  if (!Number.isFinite(amount) || amount === 0) return;
  const type = data.get("type");
  const merchant = String(data.get("merchant")).trim();
  const category = String(data.get("category")).trim();
  if (!merchant || !category) return;
  transactions.unshift({ merchant, category: `${category} · Manual`, icon: merchant[0].toUpperCase(), style: type === "income" ? "salary" : "grocery", amount: type === "expense" ? -Math.abs(amount) : Math.abs(amount), type, date: "Today" });
  localStorage.setItem("northstar.transactions", JSON.stringify(transactions));
  event.currentTarget.reset();
  calculate();
  renderTransactions();
});
document.getElementById("reset-data").addEventListener("click", () => {
  localStorage.removeItem("northstar.transactions");
  transactions = sampleTransactions.map(item => ({ ...item, type: item.amount > 0 ? "income" : "expense" }));
  calculate();
  renderTransactions();
});

const modal = document.getElementById("modal");
function showModal(title, copy) {
  document.getElementById("modal-title").textContent = title;
  document.getElementById("modal-copy").textContent = copy;
  modal.showModal();
}
document.getElementById("add-account").addEventListener("click", () => showModal("Connect an account", "Bank connections need a secure data provider and a backend. This demo stays offline and uses fictional sample accounts."));
document.getElementById("customize").addEventListener("click", () => showModal("Make this view yours", "Dashboard customization is not wired into the local demo. Your sample account view is ready to explore."));
document.getElementById("create-goal").addEventListener("click", () => showModal("Create a savings goal", "Goals are part of the Monarch-style workflow. This demo preview does not save new goals."));
document.querySelectorAll(".nav-item").forEach(link => link.addEventListener("click", event => {
  if (link.getAttribute("href") === "#overview" || link.getAttribute("href") === "#accounts" || link.getAttribute("href") === "#transactions" || link.getAttribute("href") === "#budget" || link.getAttribute("href") === "#goals") return;
  event.preventDefault();
  showModal(link.textContent.trim(), "This section is part of the product concept. The local preview includes the overview, accounts, recent activity, and monthly plan.");
}));
