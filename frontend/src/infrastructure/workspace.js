/* Native ES module extending the deployed KVM Orbit navigation. */
const base = "/api/v1/infrastructure";
const state = { tab: "networks", inventory: null, hardware: null, vm: "", user: null, busy: false, notice: null, task: null };
let root, dialog, refreshTimer;
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const enc = encodeURIComponent;
const split = value => value.split(/[\s,]+/).map(x => x.trim()).filter(Boolean);
const admin = () => state.user?.role === "admin";
const canEdit = () => admin() && !state.busy;
const stopped = () => canEdit() && state.hardware && !state.hardware.running;
const disabled = allowed => allowed ? "" : "disabled";
const names = { nat: "NAT", isolated: "Isolé", route: "Routé", bridge: "Bridge externe", direct: "Direct / macvtap" };
const size = value => value == null ? "—" : value.toLocaleString("fr-FR", { maximumFractionDigits: 2 }) + " GiB";
const status = (text, ok = false) => `<span class="infra-status ${ok ? "ok" : ""}">${esc(text)}</span>`;
const button = (text, action, id = "", allowed = canEdit()) =>
  `<button type="button" class="btn btn-sm" data-action="${action}" data-id="${esc(id)}" ${disabled(allowed)}>${esc(text)}</button>`;
const options = (values, selected) => values.map(([value, text]) => `<option value="${esc(value)}" ${String(value) === String(selected) ? "selected" : ""}>${esc(text)}</option>`).join("");
const input = (label, name, value = "", extra = "", full = false) => `<label class="infra-field ${full ? "full" : ""}">${esc(label)}<input name="${name}" value="${esc(value)}" ${extra}></label>`;
const select = (label, name, values, value, full = false) => `<label class="infra-field ${full ? "full" : ""}">${esc(label)}<select name="${name}">${options(values, value)}</select></label>`;
const check = (label, name, value) => `<label class="infra-field infra-check"><input type="checkbox" name="${name}" ${value ? "checked" : ""}>${esc(label)}</label>`;
const area = (label, name, value, help = "") => `<label class="infra-field full">${esc(label)}<textarea name="${name}">${esc(value)}</textarea><small class="infra-help">${esc(help)}</small></label>`;

async function request(path, method = "GET", data, infrastructure = true) {
  const token = localStorage.getItem("kvm_orbit_token");
  if (!token) throw new Error("Connectez-vous à KVM Orbit.");
  const response = await fetch((infrastructure ? base : "/api/v1") + path, {
    method, headers: { Authorization: "Bearer " + token, ...(data === undefined ? {} : { "Content-Type": "application/json" }) },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  const raw = response.status === 204 ? "" : await response.text();
  let result = null;
  try { result = raw ? JSON.parse(raw) : null; }
  catch { result = { detail: raw || "Le serveur a renvoyé une réponse vide." }; }
  if (!response.ok) {
    const detail = result?.detail;
    throw new Error(Array.isArray(detail) ? detail.map(x => x.msg).join(" · ") : detail || "Échec de la requête.");
  }
  return result;
}

async function refresh() {
  if (state.busy || dialog?.open) return;
  try {
    if (!state.user) state.user = await request("/auth/me", "GET", undefined, false);
    state.inventory = await request("/inventory");
    if (state.vm) state.hardware = await request("/vms/" + enc(state.vm) + "/hardware");
    if (state.hardware?.address_status === "applying") state.task = true;
    if (state.task && state.vm) {
      const result = await request("/vms/" + enc(state.vm) + "/network-task");
      if (result.status !== "running") {
        state.task = null;
        state.notice = { type: result.status === "applied" ? "success" : "error",
          text: result.status === "applied" ? "Configuration appliquée dans la VM." : result.error || "Échec de l’application dans la VM." };
      }
    }
    render();
  } catch (error) {
    state.notice = { type: "error", text: error.message };
    render();
  }
}

async function mutate(path, method, data, message) {
  state.busy = true;
  render();
  try {
    const result = await request(path, method, data);
    state.notice = { type: "success", text: message || "Modification enregistrée." };
    if (result?.result?.status === "running") state.task = true;
    return result;
  } catch (error) {
    state.notice = { type: "error", text: error.message };
    throw error;
  } finally {
    state.busy = false;
    await refresh();
  }
}

function openForm(title, content, submit) {
  dialog?.remove();
  dialog = document.createElement("dialog");
  dialog.className = "infra-dialog";
  dialog.innerHTML = `<form><header><h2>${esc(title)}</h2></header><div class="infra-form-body">
    <div class="infra-dialog-error" role="alert"></div><div class="infra-form-grid">${content}</div></div>
    <footer><button type="button" class="btn" data-cancel>Annuler</button><button type="submit" class="btn btn-primary">Vérifier</button></footer></form>`;
  document.body.append(dialog);
  dialog.querySelector("[data-cancel]").onclick = () => dialog.close();
  dialog.addEventListener("close", () => dialog.remove(), { once: true });
  dialog.querySelector("form").onsubmit = async event => {
    event.preventDefault();
    const form = event.target;
    try {
      await submit(new FormData(form));
    } catch (error) {
      const node = dialog.querySelector(".infra-dialog-error");
      if (node) { node.className = "infra-dialog-error infra-alert error"; node.textContent = error.message; }
    }
  };
  dialog.showModal();
  return dialog;
}

function review(title, summary, action) {
  openForm(title, `<div class="full infra-field"><div class="infra-review">${esc(summary)}</div></div>`, async () => {
    const submit = dialog.querySelector('[type="submit"]');
    submit.disabled = true;
    try {
      await action();
      dialog.close();
      await refresh();
    } finally { submit.disabled = false; }
  }).querySelector('[type="submit"]').textContent = "Appliquer";
}

function networksView() {
  const rows = state.inventory.networks;
  return `<div class="infra-toolbar"><p class="infra-help">Les réseaux NAT, isolés et routés peuvent gérer DHCP. Les bridges et macvtap utilisent le réseau externe.</p>${button("Créer un réseau", "network-create")}</div>
    <section class="infra-card"><div class="infra-table-wrap"><table class="infra-table"><thead><tr><th>Réseau</th><th>Type / liaison</th><th>Adressage</th><th>VM connectées</th><th>État</th><th>Actions</th></tr></thead><tbody>
    ${rows.map(n => `<tr><td><strong>${esc(n.name)}</strong></td><td>${esc(names[n.mode] || n.mode)}<small>${esc(n.bridge || n.uplink)}</small></td>
    <td>${esc(["bridge", "direct"].includes(n.mode) ? "Externe" : n.cidr)}<small>${n.dhcp ? "DHCP " + esc(n.dhcp_start) + " → " + esc(n.dhcp_end) : "DHCP externe / désactivé"}</small></td>
    <td>${esc([...new Set(n.attachments.map(x => x.vm))].join(", ") || "Aucune")}</td><td>${status(n.active ? "Actif" : "Arrêté", n.active)}</td>
    <td><div class="infra-actions">${button("Détails", "network-details", n.name, true)}${button("Modifier", "network-edit", n.name)}
    ${button(n.active ? "Arrêter" : "Démarrer", n.active ? "network-stop" : "network-start", n.name)}
    ${button("Supprimer", "network-delete", n.name)}</div></td></tr>`).join("")}</tbody></table></div></section>`;
}

function networkForm(existing) {
  const n = existing || { name: "", mode: "nat", cidr: "10.40.0.1/24", dhcp: true, dhcp_start: "10.40.0.100", dhcp_end: "10.40.0.200", autostart: true, reservations: [], dns_forwarders: [] };
  const host = state.inventory.interfaces;
  const content = input("Nom", "name", n.name, `required pattern="[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}" ${existing ? "readonly" : ""}`) +
    select("Type", "mode", Object.entries(names), n.mode) +
    `<div class="infra-field full" data-managed><div class="infra-form-grid">${input("Passerelle / préfixe", "cidr", n.cidr, "required")}${input("DNS redirecteurs", "dns", n.dns_forwarders.join(", "))}${check("Activer DHCP", "dhcp", n.dhcp)}${check("Démarrage automatique", "autostart", n.autostart)}${input("Début de plage DHCP", "dhcp_start", n.dhcp_start)}${input("Fin de plage DHCP", "dhcp_end", n.dhcp_end)}</div></div>` +
    `<div class="infra-field" data-bridge>${select("Bridge existant", "bridge", [["", "Choisir un bridge"], ...host.filter(x => x.is_bridge).map(x => [x.ifname, x.ifname])], n.bridge)}</div>` +
    `<div class="infra-field" data-uplink>${select("Interface amont", "uplink", [["", "Automatique"], ...host.filter(x => x.is_physical || x.link_type === "vlan").map(x => [x.ifname, x.ifname])], n.uplink)}</div>` +
    `<div class="infra-field" data-direct>${select("Mode macvtap", "direct_mode", [["bridge", "Bridge"], ["private", "Private"], ["vepa", "VEPA"], ["passthrough", "Passthrough"]], n.direct_mode || "bridge")}</div>
    <p class="infra-help full" data-network-help></p>`;
  const d = openForm(existing ? "Modifier le réseau" : "Créer un réseau", content, async f => {
    const payload = {
      name: f.get("name"), mode: f.get("mode"), cidr: f.get("cidr"), dhcp: f.has("dhcp"),
      dhcp_start: f.get("dhcp_start"), dhcp_end: f.get("dhcp_end"),
      bridge: f.get("mode") === "bridge" ? f.get("bridge") : "",
      uplink: ["direct", "route", "nat"].includes(f.get("mode")) ? f.get("uplink") : "",
      direct_mode: f.get("direct_mode"), reservations: n.reservations,
      dns_forwarders: split(f.get("dns")), autostart: f.has("autostart"),
    };
    if (["bridge", "direct"].includes(payload.mode)) {
      payload.reservations = []; payload.dhcp = false; payload.autostart = true;
    }
    review("Vérifier le réseau", `${payload.name} · ${names[payload.mode]}\n${["bridge", "direct"].includes(payload.mode) ? payload.bridge || payload.uplink : payload.cidr}
DHCP ${payload.dhcp ? payload.dhcp_start + " → " + payload.dhcp_end : "externe / désactivé"}
Les VM actives empêchent une modification de topologie. Les réservations peuvent être modifiées séparément.`,
      () => mutate("/networks" + (existing ? "/" + enc(n.name) : ""), existing ? "PUT" : "POST", payload, "Réseau enregistré."));
  });
  const update = () => {
    const mode = d.querySelector('[name="mode"]').value;
    for (const [selector, show] of [["[data-managed]", !["bridge","direct"].includes(mode)], ["[data-bridge]", mode === "bridge"], ["[data-uplink]", ["nat","route","direct"].includes(mode)], ["[data-direct]", mode === "direct"]]) {
      d.querySelector(selector).hidden = !show;
      d.querySelectorAll(selector + " input").forEach(x => x.required = show && x.name === "cidr");
    }
    d.querySelector("[data-network-help]").textContent = mode === "route" ? "Le réseau amont doit avoir une route vers ce sous-réseau via l’hôte." :
      mode === "direct" ? "Macvtap dépend du commutateur externe. La communication directe hôte ↔ VM peut être limitée." :
      mode === "bridge" ? "Le commutateur de l’hyperviseur externe doit autoriser les MAC des VM." : "Les plages sont vérifiées contre les autres réseaux et les interfaces de l’hôte.";
  };
  d.querySelector('[name="mode"]').onchange = update;
  update();
}

function networkDetails(name) {
  const n = state.inventory.networks.find(x => x.name === name);
  const reservationText = n.reservations.map(x => [x.mac, x.ip, x.hostname].filter(Boolean).join(" ")).join("\n");
  const content = `<div class="infra-field full"><strong>${esc(names[n.mode])} · ${esc(n.bridge || n.uplink)}</strong>
    <p class="infra-help">${esc(n.cidr)} · ${n.attachments.length} liaison(s) configurée(s)</p></div>` +
    area("Réservations DHCP", "reservations", reservationText, "Une ligne par réservation : MAC IP nom-optionnel. Exemple : 52:54:00:12:34:56 10.40.0.20 serveur") +
    `<div class="infra-field full"><strong>Baux détectés</strong>${n.leases.length ? n.leases.map(x => `<div class="infra-mono">${esc(x.ip)} · ${esc(x.mac)} · ${esc(x.hostname)}</div>`).join("") : '<p class="infra-help">Aucun bail actif.</p>'}</div>`;
  const d = openForm("Réseau " + name, content, async f => {
    const reservations = f.get("reservations").split("\n").filter(x => x.trim()).map(line => {
      const [mac, ip, hostname = "", ...rest] = line.trim().split(/\s+/);
      if (!ip || rest.length) throw new Error("Chaque ligne doit contenir MAC IP et éventuellement un nom.");
      return { mac, ip, hostname };
    });
    review("Appliquer les réservations", reservations.map(x => x.mac + " → " + x.ip + " " + x.hostname).join("\n") || "Supprimer toutes les réservations.",
      () => mutate("/networks/" + enc(name) + "/reservations", "PUT", reservations, "Réservations DHCP mises à jour. Le guest doit renouveler son bail pour changer d’adresse."));
  });
  d.querySelector('[type="submit"]').disabled = !admin() || !n.dhcp || ["bridge", "direct"].includes(n.mode);
}

async function deploymentForm() {
  const templates = await request("/templates", "GET", undefined, false);
  if (!templates.length) throw new Error("Préparez un modèle cloud dans le catalogue.");
  const pools = state.inventory.pools;
  const pool = pools.find(x => x.name === "KVM-RAID1")?.name || pools[0]?.name;
  let nicCount = 0, diskCount = 0;
  const first = templates[0];
  const content = select("Modèle cloud", "template_name", templates.map(x => [x.name, x.display_name]), first.name, true) +
    input("Nom de la VM", "name", "", 'required pattern="[a-zA-Z0-9][a-zA-Z0-9_.-]{1,62}"') +
    select("Pool du disque système", "pool_name", pools.map(x => [x.name, x.name]), pool) +
    input("vCPU", "vcpus", first.default_vcpus, 'type="number" min="1" max="64" required') +
    input("Mémoire (MiB)", "memory_mb", first.default_memory_mb, 'type="number" min="256" max="262144" required') +
    input("Disque système (GiB)", "disk_gb", first.default_disk_gb, 'type="number" min="1" max="4096" required') +
    input("Utilisateur invité", "ci_username", first.default_username, 'required pattern="[a-z_][a-z0-9_-]{0,31}"') +
    input("Mot de passe invité", "ci_password", "", 'type="password" autocomplete="new-password"') +
    area("Clé publique SSH optionnelle", "ci_ssh_key", "", "Un mot de passe ou une clé publique est nécessaire.") +
    check("Démarrer après configuration", "auto_start_now", true) +
    '<div class="infra-field full"><h3>Cartes réseau</h3><div data-new-nics></div><button type="button" class="btn" data-add-nic>Ajouter une carte</button></div>' +
    '<div class="infra-field full"><h3>Disques de données</h3><div data-new-disks></div><button type="button" class="btn" data-add-disk>Ajouter un disque</button></div>';
  const d = openForm("Déployer une VM", content, async f => {
    const interfaces = [...d.querySelectorAll("[data-new-nic]")].map(row => {
      const prefix = row.dataset.newNic;
      return { network: f.get(prefix + "network"), model: "virtio", address: {
        mode: f.get(prefix + "mode"), addresses: split(f.get(prefix + "addresses") || ""),
        gateway: f.get(prefix + "gateway") || "", dns: split(f.get(prefix + "dns") || ""),
        default_route: f.has(prefix + "default_route"), metric: Number(f.get(prefix + "metric")),
      }};
    });
    const disks = [...d.querySelectorAll("[data-new-disk]")].map(row => {
      const prefix = row.dataset.newDisk;
      return { pool: f.get(prefix + "pool"), capacity_gb: Number(f.get(prefix + "capacity")), bus: "virtio" };
    });
    const template = templates.find(x => x.name === f.get("template_name"));
    const deployment = {
      name: f.get("name"), template_name: template.name, pool_name: f.get("pool_name"),
      vcpus: Number(f.get("vcpus")), memory_mb: Number(f.get("memory_mb")), disk_gb: Number(f.get("disk_gb")),
      network_name: interfaces[0].network, ci_username: f.get("ci_username"),
      ci_password: f.get("ci_password"), ci_ssh_key: f.get("ci_ssh_key"),
      ci_packages: split(template.default_packages), keymap: "fr", graphics_type: "both",
      auto_start_now: f.has("auto_start_now"),
    };
    if (!deployment.ci_password && !deployment.ci_ssh_key.trim()) throw new Error("Renseignez un mot de passe ou une clé publique SSH.");
    review("Vérifier le déploiement", `${deployment.name} · ${template.display_name}
${deployment.vcpus} vCPU · ${deployment.memory_mb} MiB · disque système ${deployment.disk_gb} GiB
Pool ${deployment.pool_name}
Utilisateur ${deployment.ci_username}
${interfaces.map((n,i) => "NIC " + (i+1) + " · " + n.network + " · " + n.address.mode + " " + n.address.addresses.join(", ")).join("\n")}
${disks.map((disk,i) => "Disque " + (i+1) + " · " + disk.pool + " · " + disk.capacity_gb + " GiB").join("\n")}
Démarrage ${deployment.auto_start_now ? "après préparation" : "manuel"}
La première initialisation peut continuer après le démarrage de la VM.`, async () => {
      const result = await mutate("/vms/provision", "POST", { deployment, interfaces, disks }, "VM créée avec son matériel et son adressage Cloud-Init.");
      state.vm = result.result.name;
      state.tab = "hardware";
    });
  });
  const addNic = () => {
    const index = nicCount++;
    const prefix = "nic" + index + "_";
    const row = document.createElement("section");
    row.className = "infra-card"; row.dataset.newNic = prefix;
    row.innerHTML = `<div class="infra-toolbar"><strong>Carte ${index+1}</strong>${index ? '<button type="button" class="btn btn-sm" data-remove-row>Retirer</button>' : ""}</div><div class="infra-form-grid">` +
      select("Réseau", prefix + "network", state.inventory.networks.map(x => [x.name, x.name + " · " + (names[x.mode] || x.mode)]), "default") +
      select("Adressage", prefix + "mode", [["dhcp", "DHCP automatique"], ["reservation", "Réservation DHCP"], ["static", "Statique"]], "dhcp") +
      input("Adresse / préfixe", prefix + "addresses", "", 'placeholder="10.40.0.20/24"') +
      input("Passerelle statique", prefix + "gateway", "") +
      input("DNS", prefix + "dns", "") +
      input("Priorité de route", prefix + "metric", 100 + index * 100, 'type="number" min="1" required') +
      check("Route par défaut", prefix + "default_route", index === 0) + "</div>";
    row.querySelector("[data-remove-row]")?.addEventListener("click", () => row.remove());
    d.querySelector("[data-new-nics]").append(row);
  };
  const addDisk = () => {
    const prefix = "disk" + diskCount++ + "_";
    const row = document.createElement("section");
    row.className = "infra-card"; row.dataset.newDisk = prefix;
    row.innerHTML = '<div class="infra-toolbar"><strong>Disque de données</strong><button type="button" class="btn btn-sm" data-remove-row>Retirer</button></div><div class="infra-form-grid">' +
      select("Pool", prefix + "pool", pools.map(x => [x.name, x.name]), pool) +
      input("Capacité virtuelle (GiB)", prefix + "capacity", 10, 'type="number" min="1" max="4096" required') + "</div>";
    row.querySelector("[data-remove-row]").onclick = () => row.remove();
    d.querySelector("[data-new-disks]").append(row);
  };
  d.querySelector("[data-add-nic]").onclick = addNic;
  d.querySelector("[data-add-disk]").onclick = addDisk;
  d.querySelector('[name="template_name"]').onchange = () => {
    const template = templates.find(x => x.name === d.querySelector('[name="template_name"]').value);
    for (const [field, value] of Object.entries({ vcpus: template.default_vcpus, memory_mb: template.default_memory_mb, disk_gb: template.default_disk_gb, ci_username: template.default_username })) {
      d.querySelector('[name="' + field + '"]').value = value;
    }
  };
  addNic();
}


function hardwareView() {
  const h = state.hardware;
  const selector = `<div class="infra-toolbar"><label>Machine virtuelle <select id="infra-vm-select" class="select">${options([["", "Sélectionner une VM"], ...state.inventory.vms.map(x => [x.name, x.name + " · " + x.state])], state.vm)}</select></label>${button("Déployer une VM", "vm-deploy")}</div>`;
  if (!h) return selector + '<p class="infra-empty">Sélectionnez une VM pour gérer ses cartes réseau et ses disques.</p>';
  return selector + `<div class="infra-alert">${h.running ? "VM en cours d’exécution. Arrêtez-la depuis ses contrôles habituels avant de modifier le matériel." : "Les modifications matérielles seront utilisées au prochain démarrage."}</div>
    <section class="infra-card"><div class="infra-toolbar"><h2>Cartes réseau</h2>${button("Ajouter une carte", "nic-add", "", stopped())}</div>
    <div class="infra-table-wrap"><table class="infra-table"><thead><tr><th>Carte</th><th>Réseau</th><th>Adressage configuré</th><th>IP détectées</th><th>Actions</th></tr></thead><tbody>
    ${h.interfaces.map((n, i) => `<tr><td>NIC ${i+1}<small class="infra-mono">${esc(n.mac)} · ${esc(n.model)}</small></td>
    <td>${esc(n.network.network || n.network.bridge || n.network.dev)}</td>
    <td>${esc(n.profile?.mode || "Non renseigné")}<small>${esc(n.profile?.addresses?.join(", ") || "")}</small></td><td class="infra-mono">${esc(n.detected.join(", ") || "Non détectée")}</td>
    <td><div class="infra-actions">${button("Configurer", "nic-edit", n.mac, stopped())}${button("Retirer", "nic-detach", n.mac, stopped())}</div></td></tr>`).join("")}
    </tbody></table></div><p class="infra-help">Application dans le guest : ${esc(h.address_status)}. DHCP réservé fixe l’adresse sur le serveur DHCP. Une IP statique doit être appliquée dans le système invité.</p>
    <div class="infra-actions">${button("Préparer Cloud-Init", "seed", "", stopped())}${button("Appliquer via Guest Agent", "guest-apply", "", canEdit() && h.running)}
    ${state.task ? status("Application en cours…") : ""}</div></section>
    <section class="infra-card"><div class="infra-toolbar"><h2>Disques</h2>${button("Ajouter un disque", "disk-add", "", stopped())}</div>
    <div class="infra-table-wrap"><table class="infra-table"><thead><tr><th>Disque</th><th>Pool / format</th><th>Capacité virtuelle</th><th>Espace physique utilisé</th><th>Actions</th></tr></thead><tbody>
    ${h.disks.map(d => `<tr><td><strong>${esc(d.device)}</strong> · ${esc(d.bus)}<small>${esc(d.system ? "Disque système" : d.seed ? "Configuration Cloud-Init" : d.type === "cdrom" ? "Lecteur ISO" : "Disque de données")}</small><small class="infra-mono">${esc(d.path)}</small></td>
    <td>${esc(d.pool || "—")}<small>${esc(d.format)}</small></td><td>${size(d.capacity_gb)}</td><td>${size(d.allocation_gb)}</td>
    <td><div class="infra-actions">${button("Agrandir", "disk-grow", d.device, stopped() && !d.readonly && d.type === "disk")}
    ${button("Détacher", "disk-detach", d.device, stopped() && !d.readonly && !d.system && d.type === "disk")}</div></td></tr>`).join("")}</tbody></table></div>
    <p class="infra-help">Détacher conserve le volume et ses données. Après agrandissement, étendez la partition et le système de fichiers dans la VM.</p></section>`;
}

function nicForm(mac) {
  const nic = state.hardware.interfaces.find(x => x.mac === mac);
  const profile = nic?.profile || { mode: "dhcp", addresses: [], dns: [], gateway: "", default_route: true, metric: 100 };
  const content = select("Réseau", "network", state.inventory.networks.map(x => [x.name, x.name + " · " + (names[x.mode] || x.mode)]), nic?.network.network) +
    select("Modèle", "model", [["virtio", "VirtIO"], ["e1000", "Intel e1000"], ["rtl8139", "Realtek RTL8139"]], nic?.model || "virtio") +
    input("MAC", "mac", nic?.mac || "", mac ? "readonly" : 'placeholder="Générée automatiquement"') +
    select("Adressage", "mode", [["dhcp", "DHCP automatique"], ["reservation", "Réservation DHCP"], ["static", "Statique dans la VM"]], profile.mode) +
    input("Adresse(s) avec préfixe", "addresses", profile.addresses.join(", "), 'placeholder="10.40.0.20/24"') +
    input("Passerelle", "gateway", profile.gateway, 'placeholder="10.40.0.1"') +
    input("Serveurs DNS", "dns", profile.dns.join(", ")) +
    input("Priorité de route", "metric", profile.metric, 'type="number" min="1" max="65535" required') +
    check("Utiliser comme route par défaut", "default_route", profile.default_route) +
    '<p class="infra-help full">Une réservation nécessite le DHCP géré par KVM Orbit. Après enregistrement, préparez Cloud-Init pour une première initialisation ou appliquez via Guest Agent dans une VM existante.</p>';
  openForm(mac ? "Configurer la carte réseau" : "Ajouter une carte réseau", content, async f => {
    const payload = { network: f.get("network"), model: f.get("model"), mac: f.get("mac").trim(), address: {
      mode: f.get("mode"), addresses: split(f.get("addresses")), gateway: f.get("gateway").trim(),
      dns: split(f.get("dns")), default_route: f.has("default_route"), metric: Number(f.get("metric")),
    }};
    review("Vérifier la carte réseau", `Réseau ${payload.network}\nMAC ${payload.mac || "automatique"}\nMode ${payload.address.mode}\nAdresses ${payload.address.addresses.join(", ") || "DHCP"}
Passerelle ${payload.address.gateway || "automatique / aucune"}
Configuration matérielle au prochain démarrage. L’adressage dans le guest doit aussi être appliqué.`,
      () => mutate("/vms/" + enc(state.vm) + "/interfaces" + (mac ? "/" + enc(mac) : ""), mac ? "PUT" : "POST", payload, "Carte et profil enregistrés."));
  });
}

function diskForm() {
  const pools = state.inventory.pools;
  const initial = pools.find(x => x.name === "KVM-RAID1")?.name || pools[0]?.name;
  const content = select("Pool de stockage", "pool", pools.map(x => [x.name, x.name + " · libre " + size(x.available_gb)]), initial) +
    select("Connexion", "bus", [["virtio", "VirtIO"], ["scsi", "SCSI"], ["sata", "SATA"]], "virtio") +
    select("Volume", "volume", [["", "Créer un nouveau disque"]], "") +
    input("Capacité du nouveau disque (GiB)", "capacity_gb", 10, 'type="number" min="1" max="4096" required');
  const d = openForm("Ajouter un disque", content, async f => {
    const payload = { pool: f.get("pool"), volume: f.get("volume"), capacity_gb: Number(f.get("capacity_gb")), bus: f.get("bus") };
    review("Vérifier le disque", `VM ${state.vm}\nPool ${payload.pool}\n${payload.volume ? "Volume existant " + payload.volume : "Nouveau disque " + payload.capacity_gb + " GiB"}\nConnexion ${payload.bus}\nLe disque utilise une allocation fine : sa capacité virtuelle peut dépasser l’espace physique libre. Surveillez la capacité du pool. La préparation du système de fichiers se fait dans le guest après attachement.`,
      () => mutate("/vms/" + enc(state.vm) + "/disks", "POST", payload, "Disque attaché."));
  });
  const update = () => {
    const pool = pools.find(x => x.name === d.querySelector('[name="pool"]').value);
    const volumes = (pool?.volumes || []).filter(x => ["raw", "qcow2"].includes(x.format) && !x.name.endsWith(".iso") && !x.name.startsWith("base-"));
    d.querySelector('[name="volume"]').innerHTML = options([["", "Créer un nouveau disque"], ...volumes.map(x => [x.name, x.name + " · " + size(x.capacity_gb)])], "");
  };
  d.querySelector('[name="pool"]').onchange = update;
  update();
}

function hostsView() {
  const host = state.inventory.host;
  const checkpoint = host.checkpoint;
  return `<div class="infra-alert">Ubuntu est une VM imbriquée. Le commutateur externe doit autoriser les adresses MAC et les VLAN des VM connectées.</div>
    ${checkpoint.status === "pending" ? `<div class="infra-alert">Bridge ${esc(checkpoint.bridge)} en attente de confirmation. Retour automatique à la configuration précédente après ${Math.max(0, Math.round(checkpoint.expires - Date.now()/1000))} s.
    <div class="infra-actions">${button("Confirmer cette connexion", "bridge-confirm")}${button("Revenir en arrière", "bridge-rollback")}</div></div>` : ""}
    ${!host.available ? `<div class="infra-alert error">${esc(host.error)}</div>` : ""}
    <section class="infra-card"><div class="infra-toolbar"><h2>Interfaces de l’hôte</h2>${button("Créer un bridge / VLAN", "bridge-create", "", canEdit() && host.available && checkpoint.status !== "pending")}</div>
    <div class="infra-table-wrap"><table class="infra-table"><thead><tr><th>Interface</th><th>Type</th><th>Adresses</th><th>État</th></tr></thead><tbody>
    ${state.inventory.interfaces.map(x => `<tr><td class="infra-mono">${esc(x.ifname)}</td><td>${x.is_bridge ? "Bridge" : x.is_physical ? "Physique / virtuelle externe" : esc(x.link_type)}</td><td class="infra-mono">${esc(x.addr_info.map(a => a.local + "/" + a.prefixlen).join(", "))}</td><td>${esc(x.operstate)}</td></tr>`).join("")}
    </tbody></table></div></section><p class="infra-help">Un bridge sans uplink crée un segment local. Avec un uplink sans VLAN, la configuration IP de l’uplink est transférée au bridge sous checkpoint NetworkManager. Avec un VLAN, le bridge transporte ce VLAN et conserve l’adressage de l’uplink.</p>`;
}

function bridgeForm() {
  const uplinks = state.inventory.interfaces.filter(x => x.is_physical).map(x => [x.ifname, x.ifname]);
  openForm("Créer un bridge hôte", input("Nom du bridge", "bridge", "kolab", 'required pattern="ko[a-zA-Z0-9_-]{1,12}"') +
    select("Interface amont", "uplink", [["", "Aucun uplink · local"], ...uplinks], "") +
    input("VLAN optionnel", "vlan", "", 'type="number" min="1" max="4094"') +
    '<p class="infra-help full">Le changement démarre une période de confirmation de 180 secondes. Après une coupure, reconnectez-vous à la nouvelle adresse et confirmez. Sans confirmation, NetworkManager restaure la configuration précédente.</p>',
    async f => {
      const payload = { bridge: f.get("bridge"), uplink: f.get("uplink"), vlan: f.get("vlan") ? Number(f.get("vlan")) : null };
      review("Vérifier le changement hôte", `Bridge ${payload.bridge}\nUplink ${payload.uplink || "aucun"}\nVLAN ${payload.vlan || "aucun"}\n
${payload.uplink && !payload.vlan ? "L’adresse de l’uplink passe sur le bridge. La connexion SSH et le navigateur peuvent être interrompus." : "Création d’une interface supplémentaire."}
Confirmez sous 180 secondes. Sinon, retour automatique.`,
        () => mutate("/host/bridges", "POST", payload, "Checkpoint créé. Confirmez dès que la connexion est opérationnelle."));
    });
}

function forwardingView() {
  const rows = state.inventory.host.forwards;
  return `<div class="infra-toolbar"><p class="infra-help">Rediriger un port entrant de l’hôte vers une VM sur un réseau NAT. Choisissez une IP réservée pour garder une cible stable.</p>${button("Ajouter une redirection", "forward-create", "", canEdit() && state.inventory.host.available)}</div>
    <section class="infra-card"><div class="infra-table-wrap"><table class="infra-table"><thead><tr><th>Entrée</th><th>Destination</th><th>Réseau NAT</th><th>Actions</th></tr></thead><tbody>
    ${rows.map(x => `<tr><td>${esc(x.ingress)} · ${esc(x.protocol.toUpperCase())} ${x.host_port}</td><td class="infra-mono">${esc(x.target_ip)}:${x.guest_port}</td><td>${esc(x.network)}</td><td>${button("Supprimer", "forward-delete", x.id)}</td></tr>`).join("")}
    </tbody></table></div>${rows.length ? "" : '<p class="infra-empty">Aucune redirection configurée.</p>'}</section>`;
}

function forwardForm() {
  const nets = state.inventory.networks.filter(x => x.mode === "nat" && x.active);
  openForm("Ajouter une redirection NAT",
    select("Réseau NAT", "network", nets.map(x => [x.name, x.name]), nets[0]?.name) +
    select("Interface d’entrée", "ingress", state.inventory.interfaces.filter(x => x.ifname !== "lo" && !x.is_bridge && !x.ifname.startsWith("vnet")).map(x => [x.ifname, x.ifname]), "tailscale0") +
    select("Protocole", "protocol", [["tcp", "TCP"], ["udp", "UDP"]], "tcp") +
    input("Port sur l’hôte", "host_port", 2222, 'type="number" min="1" max="65535" required') +
    input("IP de la VM", "target_ip", "", 'required placeholder="192.168.122.20"') +
    input("Port dans la VM", "guest_port", 22, 'type="number" min="1" max="65535" required'),
    async f => {
      const payload = Object.fromEntries(f);
      payload.host_port = Number(payload.host_port); payload.guest_port = Number(payload.guest_port);
      review("Vérifier la redirection", `${payload.ingress} · ${payload.protocol.toUpperCase()} ${payload.host_port} → ${payload.target_ip}:${payload.guest_port}\nRéseau ${payload.network}\nLe service sera accessible aux clients autorisés à joindre cette interface.`,
        () => mutate("/forwards", "POST", payload, "Redirection enregistrée."));
    });
}

async function actions(event) {
  const node = event.target.closest("[data-action]");
  if (!node || node.disabled) return;
  const { action, id } = node.dataset;
  try {
    if (action === "refresh") return refresh();
    if (action.startsWith("tab-")) { state.tab = action.slice(4); render(); if (state.tab === "operations") await loadOperations(); return; }
    if (action === "network-create") return networkForm();
    if (action === "network-edit") return networkForm(state.inventory.networks.find(x => x.name === id));
    if (action === "network-details") return networkDetails(id);
    if (["network-start","network-stop","network-delete"].includes(action)) {
      const command = action.slice(8);
      return review("Action sur le réseau", `${command} · ${id}\nLes dépendances des VM sont contrôlées avant application.`,
        () => mutate("/networks/" + enc(id) + "/" + command, "POST", {}, "Réseau mis à jour."));
    }
    if (action === "vm-deploy") return await deploymentForm();
    if (action === "nic-add") return nicForm();
    if (action === "nic-edit") return nicForm(id);
    if (action === "nic-detach") return review("Retirer la carte réseau", `VM ${state.vm}\nMAC ${id}\nLa carte sera retirée de la configuration persistante.`,
      () => mutate("/vms/" + enc(state.vm) + "/interfaces/" + enc(id), "DELETE", undefined, "Carte retirée."));
    if (action === "disk-add") return diskForm();
    if (action === "disk-grow") {
      const disk = state.hardware.disks.find(x => x.device === id);
      return openForm("Agrandir le disque", input("Nouvelle capacité totale (GiB)", "capacity", Math.ceil(disk.capacity_gb) + 10, 'type="number" min="1" max="4096" required'), async f => {
        const capacity_gb = Number(f.get("capacity"));
        review("Vérifier l’agrandissement", `${state.vm} · ${id}\n${size(disk.capacity_gb)} → ${capacity_gb} GiB\nÉtendez ensuite la partition et le système de fichiers dans la VM.`,
          () => mutate("/vms/" + enc(state.vm) + "/disks/" + enc(id), "PATCH", { capacity_gb }, "Disque agrandi. Étendez le système de fichiers dans la VM."));
      });
    }
    if (action === "disk-detach") return review("Détacher le disque", `${state.vm} · ${id}\nLe volume reste dans son pool avec ses données.`,
      () => mutate("/vms/" + enc(state.vm) + "/disks/" + enc(id), "DELETE", undefined, "Disque détaché. Volume conservé."));
    if (action === "seed") return review("Préparer l’adressage Cloud-Init", "L’adressage sera écrit dans le seed. Une VM déjà initialisée nécessite l’application via Guest Agent ou une configuration manuelle.",
      () => mutate("/vms/" + enc(state.vm) + "/network-seed", "POST", {}, "Seed réseau préparé pour la première initialisation."));
    if (action === "guest-apply") return review("Appliquer l’adressage dans la VM", `Toutes les cartes de ${state.vm} doivent avoir un profil enregistré. Le Guest Agent et Python sont nécessaires. Les connexions réseau de la VM peuvent être interrompues. Une copie des fichiers modifiés sera conservée dans le guest.`,
      () => mutate("/vms/" + enc(state.vm) + "/network-apply", "POST", {}, "Application démarrée dans la VM."));
    if (action === "bridge-create") return bridgeForm();
    if (["bridge-confirm","bridge-rollback"].includes(action)) return mutate("/host/bridges/" + action.slice(7), "POST", { checkpoint: state.inventory.host.checkpoint.checkpoint }, "Checkpoint mis à jour.");
    if (action === "forward-create") return forwardForm();
    if (action === "forward-delete") return review("Supprimer la redirection", "Le port cessera d’être redirigé vers la VM.",
      () => mutate("/forwards/" + enc(id), "DELETE", undefined, "Redirection supprimée."));
  } catch (error) {
    state.notice = { type: "error", text: error.message };
    render();
  }
}

async function loadOperations() {
  try {
    const rows = await request("/operations");
    const table = root.querySelector("#infra-operation-list");
    if (table) table.innerHTML = rows.map(x => `<tr><td>${esc(new Date(x.started).toLocaleString())}</td><td>${esc(x.action)}</td><td>${esc(x.resource)}</td><td>${esc(x.status)}<small>${esc(x.error || "")}</small></td></tr>`).join("");
  } catch (error) { state.notice = { type: "error", text: error.message }; render(); }
}

function render() {
  if (!root) return;
  const tabs = [["networks", "Réseaux"], ["hardware", "Matériel VM"], ["hosts", "Bridges hôte & VLAN"], ["forwards", "Redirections NAT"], ["operations", "Opérations"]];
  let content = '<p class="infra-empty" role="status">Chargement…</p>';
  if (state.inventory) {
    content = state.tab === "networks" ? networksView() : state.tab === "hardware" ? hardwareView() : state.tab === "hosts" ? hostsView() : state.tab === "forwards" ? forwardingView() :
      '<section class="infra-card"><table class="infra-table"><thead><tr><th>Date</th><th>Opération</th><th>Ressource</th><th>Résultat</th></tr></thead><tbody id="infra-operation-list"></tbody></table></section>';
  }
  root.innerHTML = `<div class="infra-heading"><div><h1>Infrastructure</h1><p>Réseaux, adressage et matériel des machines virtuelles</p></div>${button(state.busy ? "Application…" : "Actualiser", "refresh", "", !state.busy)}</div>
    ${state.notice ? `<div class="infra-alert ${state.notice.type}" role="status">${esc(state.notice.text)}</div>` : ""}
    ${state.user && !admin() ? '<p class="infra-alert">Consultation. Les modifications nécessitent un administrateur.</p>' : ""}
    <nav class="infra-tabs" aria-label="Infrastructure">${tabs.map(([id,text]) => `<button type="button" class="btn" data-action="tab-${id}" aria-selected="${state.tab === id}">${text}</button>`).join("")}</nav>${content}`;
  root.onclick = actions;
  const vmSelect = root.querySelector("#infra-vm-select");
  if (vmSelect) vmSelect.onchange = async () => { state.vm = vmSelect.value; state.hardware = null; state.task = null; await refresh(); };
}

function mount() {
  const nav = document.querySelector(".nav-list");
  const main = document.querySelector(".main-area");
  if (!nav || !main) {
    root = undefined;
    document.body.classList.remove("orbit-infra-open");
    clearInterval(refreshTimer);
    return;
  }
  if (!document.getElementById("orbit-infra-nav")) {
    const navButton = document.createElement("button");
    navButton.id = "orbit-infra-nav";
    navButton.className = "nav-item";
    navButton.innerHTML = '<span class="nav-item-left">Infrastructure</span>';
    navButton.onclick = async () => {
      document.body.classList.add("orbit-infra-open");
      root.hidden = false;
      navButton.classList.add("active");
      state.notice = null;
      await refresh();
      clearInterval(refreshTimer);
      refreshTimer = setInterval(() => {
        if (document.body.classList.contains("orbit-infra-open") && !document.hidden) refresh();
      }, 12000);
    };
    nav.append(navButton);
    nav.addEventListener("click", event => {
      if (!event.target.closest("#orbit-infra-nav")) {
        document.body.classList.remove("orbit-infra-open");
        document.getElementById("orbit-infra-nav")?.classList.remove("active");
        if (root) root.hidden = true;
        clearInterval(refreshTimer);
      }
    });
  }
  if (!root || !root.isConnected) {
    root = document.createElement("section");
    root.id = "orbit-infrastructure"; root.hidden = true;
    main.append(root);
  }
}
let scheduled = false;
new MutationObserver(() => {
  if (!scheduled) {
    scheduled = true;
    queueMicrotask(() => { scheduled = false; mount(); });
  }
}).observe(document.documentElement, { childList: true, subtree: true });
mount();
