/**
 * Job Hunter - your personal Google Drive recorder.
 *
 * Paste this whole file into a new project at https://script.google.com, change SECRET below,
 * then Deploy > New deployment > Web app (Execute as: Me, Who has access: Anyone).
 * Put the Web app URL and the SECRET into the job hunter's settings.
 *
 * It only creates and updates things inside the "Job Applications" folder of your Drive.
 * Requests without the SECRET are refused.
 */
const SECRET = 'CHANGE-ME-to-a-long-random-phrase';
const ROOT_NAME = 'Job Applications';
const TODO_NAME = 'To apply yourself';
const LOG_NAME = 'Applications Log';
const HEADERS = ['Date applied', 'Company', 'Position', 'Location', 'Method', 'Job link',
                 'Fit score', 'Drive folder', 'Interview?', 'Notes'];

function doPost(e) {
  let req;
  try { req = JSON.parse(e.postData.contents); } catch (err) { return out({ok: false, error: 'bad request'}); }
  if (SECRET.indexOf('CHANGE-ME') === 0 || req.secret !== SECRET) return out({ok: false, error: 'wrong secret'});
  const lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    switch (req.action) {
      case 'ping':   return out({ok: true});
      case 'record': return out(record(req));
      case 'todo':   return out(todo(req));
      case 'done':   return out(done(req));
      default:       return out({ok: false, error: 'unknown action'});
    }
  } catch (err) {
    return out({ok: false, error: String(err)});
  } finally {
    lock.releaseLock();
  }
}

function root() {
  const it = DriveApp.getFoldersByName(ROOT_NAME);
  return it.hasNext() ? it.next() : DriveApp.createFolder(ROOT_NAME);
}

function child(parent, name) {
  const it = parent.getFoldersByName(name);
  return it.hasNext() ? it.next() : null;
}

function saveFiles(folder, files) {
  (files || []).forEach(function (f) {
    const existing = folder.getFilesByName(f.name);
    if (existing.hasNext()) return;  // retries never create duplicates
    folder.createFile(Utilities.newBlob(Utilities.base64Decode(f.data), f.mime, f.name));
  });
}

/** An application was sent: folder with the exact files + one row in the log sheet. */
function record(req) {
  const r = root();
  let folder = child(r, req.folder_name);
  const isNew = !folder;
  if (isNew) folder = r.createFolder(req.folder_name);
  saveFiles(folder, req.files);
  if (isNew) logSheet(r).appendRow(req.row.concat([folder.getUrl()]).slice(0, 8).concat(['', '']));
  return {ok: true, url: folder.getUrl()};
}

/** A job you need to submit yourself: CV, letter and instructions, ready on your phone. */
function todo(req) {
  const r = root();
  const t = child(r, TODO_NAME) || r.createFolder(TODO_NAME);
  const folder = child(t, req.folder_name) || t.createFolder(req.folder_name);
  saveFiles(folder, req.files);
  return {ok: true, url: folder.getUrl()};
}

/** You applied (or skipped): remove it from "To apply yourself". */
function done(req) {
  const r = root();
  const t = child(r, TODO_NAME);
  if (!t) return {ok: true};
  const f = child(t, req.folder_name);
  if (f) f.setTrashed(true);
  return {ok: true};
}

function logSheet(r) {
  const it = r.getFilesByName(LOG_NAME);
  if (it.hasNext()) return SpreadsheetApp.open(it.next()).getSheets()[0];
  const ss = SpreadsheetApp.create(LOG_NAME);
  DriveApp.getFileById(ss.getId()).moveTo(r);
  const sh = ss.getSheets()[0];
  sh.appendRow(HEADERS);
  sh.setFrozenRows(1);
  sh.getRange(1, 1, 1, HEADERS.length).setFontWeight('bold');
  return sh;
}

function out(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
