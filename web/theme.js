/* Theme controller: syncs <meta name="color-scheme"> with localStorage and OS preference. */
(() => {
  const STORAGE_KEY = 'color-scheme';
  const DARK_QUERY = '(prefers-color-scheme: dark)';
  const media = typeof window.matchMedia === 'function' ? window.matchMedia(DARK_QUERY) : null;

  function getStoredScheme() {
    try {
      const value = localStorage.getItem(STORAGE_KEY);
      return value === 'light' || value === 'dark' ? value : null;
    } catch {
      return null;
    }
  }

  function getSystemScheme() {
    return media && media.matches ? 'dark' : 'light';
  }

  function getEffectiveScheme() {
    return getStoredScheme() || getSystemScheme();
  }

  function syncMetaAndUI() {
    const stored = getStoredScheme();
    const sys = getSystemScheme();
    const effective = stored || sys;
    const choice = stored || 'system';

    const metaScheme = document.querySelector('meta[name="color-scheme"]');
    if (metaScheme) metaScheme.content = stored || 'light dark';

    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) metaTheme.content = effective === 'dark' ? '#181c24' : '#b42332';

    const hint = document.getElementById('theme-system-hint');
    if (hint) {
      const sysLabel = sys === 'dark' ? 'gelap' : 'terang';
      hint.textContent =
        choice === 'system'
          ? `Mengikuti pengaturan sistem (saat ini ${sysLabel}).`
          : `Mode ${choice === 'dark' ? 'gelap' : 'terang'} dipilih secara manual (sistem saat ini ${sysLabel}).`;
    }

    const sysBtn = document.querySelector('#theme-mode-group [data-theme-choice="system"]');
    if (sysBtn) {
      sysBtn.textContent = `Sistem (${sys === 'dark' ? 'Gelap' : 'Terang'})`;
    }

    document.querySelectorAll('#theme-mode-group [data-theme-choice]').forEach(btn => {
      const active = btn.dataset.themeChoice === choice;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    });

    const toggleBtn = document.getElementById('btn-theme-toggle');
    if (toggleBtn) {
      const label = effective === 'dark' ? 'Aktifkan mode terang' : 'Aktifkan mode gelap';
      toggleBtn.setAttribute('title', label);
    }
  }

  function applyScheme(choice) {
    try {
      if (choice === 'light' || choice === 'dark') {
        localStorage.setItem(STORAGE_KEY, choice);
      } else {
        localStorage.removeItem(STORAGE_KEY);
      }
    } catch {
      // Ignore storage failures; still update the live document meta.
    }
    const metaScheme = document.querySelector('meta[name="color-scheme"]');
    if (metaScheme) {
      metaScheme.content = choice === 'light' || choice === 'dark' ? choice : 'light dark';
    }
    syncMetaAndUI();
  }

  function toggleComfortScheme() {
    const target = getEffectiveScheme() === 'dark' ? 'light' : 'dark';
    const sys = getSystemScheme();
    applyScheme(target === sys ? 'system' : target);
  }

  document.addEventListener('DOMContentLoaded', () => {
    syncMetaAndUI();
    document.getElementById('btn-theme-toggle')?.addEventListener('click', toggleComfortScheme);
    document.querySelectorAll('#theme-mode-group [data-theme-choice]').forEach(btn => {
      btn.addEventListener('click', () => applyScheme(btn.dataset.themeChoice || 'system'));
    });
  });

  if (media) {
    const onSystemChange = () => syncMetaAndUI();
    if (typeof media.addEventListener === 'function') {
      media.addEventListener('change', onSystemChange);
    } else if (typeof media.addListener === 'function') {
      media.addListener(onSystemChange);
    }
  }

  window.addEventListener('storage', event => {
    if (event.key === STORAGE_KEY || event.key === null) syncMetaAndUI();
  });
})();
