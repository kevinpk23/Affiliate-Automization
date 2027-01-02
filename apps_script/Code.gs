/**
 * Apps Script untuk spreadsheet "Affiliate Link For Threads Automation".
 *
 * Dua tugas:
 * 1. doGet  -> mengirim draf berstatus "Disetujui" ke repo (dipakai sync_sheet_to_queue.py).
 * 2. doPost -> mengubah Status Review menjadi "Sudah Masuk Queue".
 * 3. pingGitHub -> memicu workflow GitHub Actions tiap slot jadwal (10 utas/hari).
 *
 * Versi ini tidak memakai nama tab tetap. Semua tab yang namanya memuat kata
 * "batch" dan punya header "Batch ID" + "Status Review" akan dibaca.
 * Nama kolom dicocokkan dengan longgar, jadi "Topic Tag", "topic tag",
 * "Topic_Tag", atau "Topik" semuanya terbaca.
 */

const API_TOKEN = "threads-aff-2026-9xK2mP";
const APPROVED_STATUS = "disetujui";
const QUEUED_STATUS = "Sudah Masuk Queue";
const TAB_KEYWORD = "batch"; // hanya tab yang namanya memuat kata ini
const DEFAULT_SLOTS = "08:00,09:30,11:00,12:30,14:00,15:30,17:00,18:30,20:00,21:30";
const RETRY_WINDOW_MINUTES = 25; // masih boleh dispatch selama 25 menit setelah jam slot

// Nama kolom yang dicari. Semua dibandingkan tanpa huruf besar, spasi, dan tanda baca.
const COLUMNS = {
  batch_id: ["batchid"],
  status: ["statusreview"],
  jadwal: ["jadwaltargetwib", "jadwaltarget", "jadwal"],
  tipe: ["tipe", "tipekonten"],
  topic_tag: ["topictag", "topik", "topic", "tag"],
  post_1: ["post1hook", "post1", "hook"],
  reply_1: ["reply1isi", "reply1"],
  reply_2: ["reply2linkcta", "reply2", "linkcta"],
  link_gambar: ["linkgambar", "linkgambarproduk", "gambar"],
  link_gambar_post1: ["linkgambarpost1", "gambarpost1"],
  link_gambar_reply1: ["linkgambarreply1", "gambarreply1"],
  link_gambar_reply2: ["linkgambarreply2", "gambarreply2"],
  catatan: ["catatanrevisiuser", "catatan"],
};

function norm_(value) {
  return String(value == null ? "" : value)
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "");
}

function jsonResponse_(payload) {
  return ContentService.createTextOutput(JSON.stringify(payload)).setMimeType(
    ContentService.MimeType.JSON
  );
}

/** Cari baris header dan peta kolom pada satu tab. */
function findHeaderInfo_(values) {
  const limit = Math.min(values.length, 30);
  for (let i = 0; i < limit; i++) {
    const row = values[i].map(norm_);
    if (row.indexOf("batchid") !== -1 && row.indexOf("statusreview") !== -1) {
      const colMap = {};
      row.forEach(function (name, idx) {
        if (name && colMap[name] === undefined) colMap[name] = idx;
      });
      return { headerRowIndex: i, colMap: colMap };
    }
  }
  return null;
}

/** Ambil nilai sel berdasarkan daftar nama kolom alternatif. */
function cell_(row, colMap, keys) {
  for (let i = 0; i < keys.length; i++) {
    const idx = colMap[keys[i]];
    if (idx !== undefined && idx < row.length) {
      const value = row[idx];
      if (value !== null && value !== undefined && String(value).trim() !== "") {
        return String(value).trim();
      }
    }
  }
  return "";
}

function batchSheets_() {
  const sheets = SpreadsheetApp.getActiveSpreadsheet().getSheets();
  const result = [];
  for (let i = 0; i < sheets.length; i++) {
    const name = sheets[i].getName();
    if (norm_(name).indexOf(TAB_KEYWORD) === -1) continue;
    const values = sheets[i].getDataRange().getValues();
    const header = findHeaderInfo_(values);
    if (!header) continue;
    result.push({ sheet: sheets[i], values: values, header: header });
  }
  return result;
}

function doGet(e) {
  const params = (e && e.parameter) || {};
  if (params.token !== API_TOKEN) {
    return jsonResponse_({ ok: false, error: "Unauthorized" });
  }
  const onlyTab = params.tab ? norm_(params.tab) : "";

  const targets = batchSheets_();
  if (targets.length === 0) {
    return jsonResponse_({
      ok: false,
      error:
        "Tidak ada tab yang punya header 'Batch ID' dan 'Status Review'. " +
        "Pastikan nama tab memuat kata 'batch'.",
    });
  }

  const items = [];
  const missing = {};
  const tabs = [];

  targets.forEach(function (target) {
    const tabName = target.sheet.getName();
    if (onlyTab && norm_(tabName) !== onlyTab) return;
    tabs.push(tabName);

    const colMap = target.header.colMap;
    const optionalCols = {
      link_gambar_post1: true,
      link_gambar_reply1: true,
      link_gambar_reply2: true,
    };
    Object.keys(COLUMNS).forEach(function (key) {
      if (optionalCols[key]) return;
      const found = COLUMNS[key].some(function (name) {
        return colMap[name] !== undefined;
      });
      if (!found) {
        missing[key] = missing[key] || [];
        missing[key].push(tabName);
      }
    });

    const values = target.values;
    for (let r = target.header.headerRowIndex + 1; r < values.length; r++) {
      const row = values[r];
      const batchId = cell_(row, colMap, COLUMNS.batch_id);
      const status = norm_(cell_(row, colMap, COLUMNS.status));
      if (!batchId || status !== APPROVED_STATUS) continue;

      items.push({
        row_number: r + 1,
        tab: tabName,
        batch_id: batchId,
        jadwal_target: cell_(row, colMap, COLUMNS.jadwal),
        tipe: cell_(row, colMap, COLUMNS.tipe),
        topic_tag: cell_(row, colMap, COLUMNS.topic_tag),
        post_1: cell_(row, colMap, COLUMNS.post_1),
        reply_1: cell_(row, colMap, COLUMNS.reply_1),
        reply_2: cell_(row, colMap, COLUMNS.reply_2),
        link_gambar: cell_(row, colMap, COLUMNS.link_gambar),
        link_gambar_post1: cell_(row, colMap, COLUMNS.link_gambar_post1),
        link_gambar_reply1: cell_(row, colMap, COLUMNS.link_gambar_reply1),
        link_gambar_reply2: cell_(row, colMap, COLUMNS.link_gambar_reply2),
        catatan: cell_(row, colMap, COLUMNS.catatan),
      });
    }
  });

  const warnings = [];
  Object.keys(missing).forEach(function (key) {
    warnings.push("Kolom '" + key + "' tidak ditemukan di tab: " + missing[key].join(", "));
  });

  return jsonResponse_({
    ok: true,
    count: items.length,
    tabs: tabs,
    warnings: warnings,
    items: items,
  });
}

function doPost(e) {
  try {
    const body = JSON.parse((e && e.postData && e.postData.contents) || "{}");
    if (body.token !== API_TOKEN) {
      return jsonResponse_({ ok: false, error: "Unauthorized" });
    }

    const batchIds = {};
    (body.batch_ids || []).forEach(function (id) {
      batchIds[norm_(id)] = true;
    });
    const wanted = Object.keys(batchIds);
    if (wanted.length === 0) {
      return jsonResponse_({ ok: true, updated: 0 });
    }

    let updated = 0;
    let skipped = 0;
    batchSheets_().forEach(function (target) {
      const colMap = target.header.colMap;
      const batchCol = colMap["batchid"];
      const statusCol = colMap["statusreview"];
      if (batchCol === undefined || statusCol === undefined) return;

      for (let r = target.header.headerRowIndex + 1; r < target.values.length; r++) {
        const batchId = norm_(target.values[r][batchCol]);
        if (!batchId || !batchIds[batchId]) continue;
        const cell = target.sheet.getRange(r + 1, statusCol + 1);
        const current = cell.getValue();
        if (norm_(current) === norm_(QUEUED_STATUS)) {
          skipped++;
          continue;
        }
        cell.setValue(QUEUED_STATUS);
        updated++;
      }
    });

    return jsonResponse_({ ok: true, updated: updated, skipped: skipped });
  } catch (err) {
    return jsonResponse_({ ok: false, error: String(err) });
  }
}

/* ---------------------------------------------------------------------------
 * Penjadwal: minta GitHub Actions memposting satu utas di setiap slot jadwal.
 * Jalankan setupAutomation() satu kali. Setelah itu trigger berjalan sendiri.
 * ------------------------------------------------------------------------- */

function toMinutes_(hhmm) {
  const parts = String(hhmm).split(":");
  return parseInt(parts[0], 10) * 60 + parseInt(parts[1] || "0", 10);
}

function dispatchWorkflow_(token, repo, workflow, branch) {
  const url =
    "https://api.github.com/repos/" + repo + "/actions/workflows/" + workflow + "/dispatches";
  const response = UrlFetchApp.fetch(url, {
    method: "post",
    contentType: "application/json",
    headers: {
      Authorization: "Bearer " + token,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
    },
    payload: JSON.stringify({ ref: branch }),
    muteHttpExceptions: true,
  });
  const code = response.getResponseCode();
  return { ok: code === 204, message: code + " " + response.getContentText() };
}

function pingGitHub() {
  const props = PropertiesService.getScriptProperties();
  const token = props.getProperty("GITHUB_TOKEN");
  const repo = props.getProperty("GITHUB_REPO");
  const workflow = props.getProperty("GITHUB_WORKFLOW") || "autopost.yml";
  const branch = props.getProperty("GITHUB_BRANCH") || "main";

  if (!token || !repo) {
    Logger.log("GITHUB_TOKEN atau GITHUB_REPO belum diisi di Script Properties.");
    return;
  }

  const timezone = "Asia/Jakarta";
  const now = new Date();
  const today = Utilities.formatDate(now, timezone, "yyyy-MM-dd");
  const nowMinutes = toMinutes_(Utilities.formatDate(now, timezone, "HH:mm"));
  const slots = (props.getProperty("SLOTS") || DEFAULT_SLOTS)
    .split(",")
    .map(function (slot) {
      return slot.trim();
    })
    .filter(String);

  cleanupOldKeys_(props, today);

  for (let i = 0; i < slots.length; i++) {
    const slot = slots[i];
    if (slot.indexOf(":") === -1) continue;
    const diff = nowMinutes - toMinutes_(slot);
    if (diff < 0 || diff > RETRY_WINDOW_MINUTES) continue;

    const key = "DISPATCH_" + today + "_" + slot.replace(":", "");
    if (props.getProperty(key)) continue;

    const result = dispatchWorkflow_(token, repo, workflow, branch);
    if (result.ok) {
      props.setProperty(key, new Date().toISOString());
      Logger.log("Dispatch terkirim untuk slot " + slot + " (" + today + ").");
    } else {
      Logger.log("Dispatch gagal: " + result.message);
    }
    return;
  }
}

function cleanupOldKeys_(props, today) {
  const keys = props.getKeys();
  for (let i = 0; i < keys.length; i++) {
    const key = keys[i];
    if (key.indexOf("DISPATCH_") === 0 && key.indexOf("DISPATCH_" + today) !== 0) {
      props.deleteProperty(key);
    }
  }
}

/** Jalankan sekali setelah mengisi Script Properties. */
function setupAutomation() {
  const props = PropertiesService.getScriptProperties();
  if (!props.getProperty("SLOTS")) props.setProperty("SLOTS", DEFAULT_SLOTS);

  ScriptApp.getProjectTriggers().forEach(function (trigger) {
    if (trigger.getHandlerFunction() === "pingGitHub") {
      ScriptApp.deleteTrigger(trigger);
    }
  });
  ScriptApp.newTrigger("pingGitHub").timeBased().everyMinutes(10).create();

  const missing = ["GITHUB_TOKEN", "GITHUB_REPO", "GITHUB_WORKFLOW", "GITHUB_BRANCH"].filter(
    function (key) {
      return !props.getProperty(key);
    }
  );
  if (missing.length > 0) {
    Logger.log("Trigger aktif. Masih perlu diisi: " + missing.join(", "));
  } else {
    Logger.log("Trigger aktif. Cek tiap 10 menit, dispatch sekali per slot jadwal.");
  }
}

/** Uji manual: kirim satu dispatch sekarang. */
function testDispatch() {
  const props = PropertiesService.getScriptProperties();
  const result = dispatchWorkflow_(
    props.getProperty("GITHUB_TOKEN"),
    props.getProperty("GITHUB_REPO"),
    props.getProperty("GITHUB_WORKFLOW") || "autopost.yml",
    props.getProperty("GITHUB_BRANCH") || "main"
  );
  Logger.log(result.ok ? "OK: dispatch terkirim." : "GAGAL: " + result.message);
}

/** Hentikan trigger penjadwal. */
function stopAutomation() {
  ScriptApp.getProjectTriggers().forEach(function (trigger) {
    if (trigger.getHandlerFunction() === "pingGitHub") {
      ScriptApp.deleteTrigger(trigger);
    }
  });
  Logger.log("Trigger penjadwal dihentikan.");
}
