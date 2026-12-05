/* Profile attachment: uploaded locally, applied to reports after Simpan profil. */
let parafBusy = false;
let parafRequest = 0;

function parafURL(id) { return /^[a-f0-9]{64}$/.test(id) ? `/api/paraf/${id}.png` : ''; }
function renderParaf() {
  const id = $('peg-paraf-id').value, url = parafURL(id);
  $('paraf-preview').hidden = !url;
  $('paraf-empty').hidden = !!url;
  if (url) $('paraf-image').src = url; else $('paraf-image').removeAttribute('src');
  $('btn-remove-paraf').hidden = !url;
  $('btn-remove-paraf').disabled = parafBusy;
  $('peg-paraf-file').disabled = parafBusy;
  $('btn-save-pegawai').disabled = parafBusy;
  $('paraf-upload-status').textContent = parafBusy ? 'Mengunggah paraf…' : 'Gambar diterapkan ke laporan setelah Simpan profil.';
}
function resetParafUpload() {
  parafRequest++; parafBusy = false;
  $('peg-paraf-file').value = ''; $('paraf-error').hidden = true; renderParaf();
}
async function uploadParaf(file) {
  if (!file || parafBusy) return;
  const request = ++parafRequest;
  $('paraf-error').hidden = true;
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 10 * 1024 * 1024) {
    $('paraf-error').textContent = 'Pilih JPG, PNG, atau WebP maksimal 10 MB.'; $('paraf-error').hidden = false; $('peg-paraf-file').value = ''; return;
  }
  parafBusy = true; renderParaf();
  try {
    const data = await new Promise((resolve, reject) => { const reader = new FileReader(); reader.onload = () => resolve(reader.result); reader.onerror = () => reject(new Error('File tidak dapat dibaca. Pilih gambar lain.')); reader.readAsDataURL(file); });
    const result = await fetchJSON('/api/paraf', postOptions({ name: file.name, data }));
    if (request !== parafRequest) return;
    $('peg-paraf-id').value = result.id;
    $('peg-paraf-id').dispatchEvent(new Event('input', { bubbles: true }));
  } catch (error) {
    if (request !== parafRequest) return;
    $('paraf-error').textContent = `Paraf belum diunggah. ${error.message}`; $('paraf-error').hidden = false;
  } finally {
    if (request === parafRequest) { parafBusy = false; $('peg-paraf-file').value = ''; renderParaf(); }
  }
}
function setupParaf() {
  window.addEventListener('beforeunload', event => { if (parafBusy) { event.preventDefault(); event.returnValue = ''; } });
  $('peg-paraf-file').addEventListener('change', event => uploadParaf(event.target.files[0]));
  $('btn-remove-paraf').addEventListener('click', () => {
    if (parafBusy) return;
    $('peg-paraf-id').value = ''; $('paraf-error').hidden = true;
    $('peg-paraf-id').dispatchEvent(new Event('input', { bubbles: true })); renderParaf();
  });
  $('paraf-image').addEventListener('error', () => {
    if (!$('peg-paraf-id').value) return;
    $('paraf-error').textContent = 'Gambar paraf tidak dapat dimuat. Pilih gambar kembali, lalu Simpan profil.'; $('paraf-error').hidden = false;
  });
}
