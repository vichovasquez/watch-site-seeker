// Security & URL Sanitization Helpers
    function escapeHtml(str) {
      return String(str ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
    }

    function safeHttpUrl(url) {
      if (!url) return '#';
      const trimmed = String(url).trim();
      if (/^https?:\/\//i.test(trimmed) || trimmed.startsWith('/')) {
        return trimmed;
      }
      return '#';
    }

    function buildDealerDirectSearchUrl(site, query) {
      const q = (query || '').trim();
      const safeBase = safeHttpUrl(site && site.url);
      if (!q || safeBase === '#') return safeBase;
      if (site && site.custom_search_url) {
        const formatted = site.custom_search_url
          .replace(/\{q\}/g, encodeURIComponent(q))
          .replace(/\{query\}/g, encodeURIComponent(q));
        return safeHttpUrl(formatted);
      }
      try {
        const origin = new URL(safeBase).origin;
        return `${origin}/search?q=${encodeURIComponent(q)}`;
      } catch {
        return safeBase;
      }
    }

    // --- NON-BLOCKING TOAST NOTIFICATIONS ---
    function showToast(message, type = 'info', durationMs = 3500) {
      const container = document.getElementById('toastContainer');
      if (!container) {
        console.log(`[${type}] ${message}`);
        return;
      }
      const styles = {
        success: { bg: 'bg-emerald-950/95 border-emerald-500/50 text-emerald-200', icon: 'fa-circle-check text-emerald-400' },
        error:   { bg: 'bg-rose-950/95 border-rose-500/50 text-rose-200',       icon: 'fa-circle-exclamation text-rose-400' },
        warning: { bg: 'bg-amber-950/95 border-amber-500/50 text-amber-200',    icon: 'fa-triangle-exclamation text-amber-400' },
        info:    { bg: 'bg-slate-900/95 border-blue-500/40 text-slate-100',     icon: 'fa-circle-info text-blue-400' }
      }[type] || { bg: 'bg-slate-900/95 border-slate-700 text-slate-100', icon: 'fa-circle-info text-amber-400' };

      const toast = document.createElement('div');
      toast.className = `pointer-events-auto px-4 py-3 rounded-2xl border shadow-2xl backdrop-blur-md flex items-center justify-between gap-3 text-xs font-semibold transition-all duration-300 ${styles.bg}`;
      toast.innerHTML = `
        <div class="flex items-center gap-2.5">
          <i class="fa-solid ${styles.icon} text-sm"></i>
          <span>${escapeHtml(message)}</span>
        </div>
        <button type="button" class="text-slate-400 hover:text-white transition p-0.5" aria-label="Dismiss">
          <i class="fa-solid fa-xmark"></i>
        </button>
      `;
      const dismiss = () => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateY(8px)';
        setTimeout(() => toast.remove(), 250);
      };
      toast.querySelector('button').addEventListener('click', dismiss);
      container.appendChild(toast);
      setTimeout(dismiss, durationMs);
    }

    // --- PERSISTED UI PREFERENCES & RECENT SEARCH HISTORY ---
    const UI_PREFS_KEY = 'vicho_ui_prefs_v1';
    const RECENT_SEARCHES_KEY = 'vicho_recent_searches_v1';

    function loadUiPrefs() {
      try {
        return JSON.parse(localStorage.getItem(UI_PREFS_KEY) || '{}') || {};
      } catch {
        return {};
      }
    }

    function saveUiPrefs() {
      try {
        const prefs = {
          viewMode: currentViewMode,
          sortBy: sortSelect ? sortSelect.value : 'score',
          sortField: activeSortField,
          sortDir: activeSortDir,
          pricedOnly: filterPricedOnly ? filterPricedOnly.checked : false,
          boxPapers: filterBoxPapers ? filterBoxPapers.checked : false,
          deduplicate: filterDeduplicate ? filterDeduplicate.checked : true
        };
        localStorage.setItem(UI_PREFS_KEY, JSON.stringify(prefs));
      } catch {}
    }

    function applySavedUiPrefs() {
      const prefs = loadUiPrefs();
      if (prefs.viewMode === 'table' || prefs.viewMode === 'grid') {
        setViewMode(prefs.viewMode, false);
      }
      if (prefs.sortField && ['title', 'ref', 'store', 'price', 'score'].includes(prefs.sortField)) {
        activeSortField = prefs.sortField;
        activeSortDir = prefs.sortDir === 'asc' ? 'asc' : 'desc';
        syncDropdownFromSort();
      } else if (prefs.sortBy && sortSelect) {
        sortSelect.value = prefs.sortBy;
        syncSortFromDropdown(prefs.sortBy);
      }
      updateTableSortIndicators();
      if (typeof prefs.pricedOnly === 'boolean' && filterPricedOnly) {
        filterPricedOnly.checked = prefs.pricedOnly;
      }
      if (typeof prefs.boxPapers === 'boolean' && filterBoxPapers) {
        filterBoxPapers.checked = prefs.boxPapers;
      }
      if (typeof prefs.deduplicate === 'boolean' && filterDeduplicate) {
        filterDeduplicate.checked = prefs.deduplicate;
      }
    }

    function getRecentSearches() {
      try {
        const arr = JSON.parse(localStorage.getItem(RECENT_SEARCHES_KEY) || '[]');
        return Array.isArray(arr) ? arr.filter(x => typeof x === 'string' && x.trim()) : [];
      } catch {
        return [];
      }
    }

    function recordRecentSearch(query) {
      const clean = (query || '').trim();
      if (!clean) return;
      try {
        const existing = getRecentSearches().filter(q => q.toLowerCase() !== clean.toLowerCase());
        existing.unshift(clean);
        localStorage.setItem(RECENT_SEARCHES_KEY, JSON.stringify(existing.slice(0, 8)));
        renderRecentSearches();
      } catch {}
    }

    function renderRecentSearches() {
      const bar = document.getElementById('recentSearchesBar');
      const list = document.getElementById('recentSearchesList');
      if (!bar || !list) return;
      const items = getRecentSearches();
      if (items.length === 0) {
        bar.classList.add('hidden');
        return;
      }
      bar.classList.remove('hidden');
      list.innerHTML = '';
      items.forEach(q => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'px-2.5 py-0.5 rounded-full bg-slate-800/80 hover:bg-amber-500/20 border border-slate-700/80 hover:border-amber-500/40 text-slate-300 hover:text-amber-300 font-mono transition';
        btn.textContent = q;
        btn.addEventListener('click', () => {
          searchInput.value = q;
          btnClearSearch.classList.remove('hidden');
          executeSearch(q);
        });
        list.appendChild(btn);
      });
    }

// State
    let currentSites = [];
    let currentReferences = []; // list of string refs
    let selectedReferences = new Set(); // set of selected refs
    let currentResults = [];
    let isSearching = false;
    let isBatchRunning = false;
    let searchStartTime = 0;
    let timerInterval = null;
    let searchAbortController = null;

    // DOM Elements
    const searchForm = document.getElementById('searchForm');
    const searchInput = document.getElementById('searchInput');
    const btnClearSearch = document.getElementById('btnClearSearch');
    const btnSearch = document.getElementById('btnSearch');
    const btnStopSearch = document.getElementById('btnStopSearch');
    const btnStatusStopSearch = document.getElementById('btnStatusStopSearch');
    const searchStatusSection = document.getElementById('searchStatusSection');
    const searchStatusText = document.getElementById('searchStatusText');
    const searchTimer = document.getElementById('searchTimer');
    const sitePillsContainer = document.getElementById('sitePillsContainer');
    const resultsGrid = document.getElementById('resultsGrid');
    const emptyState = document.getElementById('emptyState');
    const noMatchesState = document.getElementById('noMatchesState');
    const totalMatchesBadge = document.getElementById('totalMatchesBadge');
    const resultsSummaryText = document.getElementById('resultsSummaryText');
    const filterRefSelect = document.getElementById('filterRefSelect');
    const filterStoreSelect = document.getElementById('filterStoreSelect');
    const sortSelect = document.getElementById('sortSelect');
    const btnExportCsv = document.getElementById('btnExportCsv');
    const btnSyncGdoc = document.getElementById('btnSyncGdoc');
    const btnSyncSiteGdoc = document.getElementById('btnSyncSiteGdoc');

    // References DOM Elements
    const refSelectionBadge = document.getElementById('refSelectionBadge');
    const referencesChipsContainer = document.getElementById('referencesChipsContainer');
    const btnSearchSelectedRefs = document.getElementById('btnSearchSelectedRefs');
    const btnSearchSelectedText = document.getElementById('btnSearchSelectedText');
    const btnSelectAllRefs = document.getElementById('btnSelectAllRefs');
    const btnDeselectAllRefs = document.getElementById('btnDeselectAllRefs');
    const btnSyncRefGdoc = document.getElementById('btnSyncRefGdoc');
    const inlineAddRefInput = document.getElementById('inlineAddRefInput');
    const btnInlineAddRef = document.getElementById('btnInlineAddRef');
    const btnToggleRefEditor = document.getElementById('btnToggleRefEditor');
    const refEditorToggleText = document.getElementById('refEditorToggleText');
    const refEditorContainer = document.getElementById('refEditorContainer');
    const rawRefsTextarea = document.getElementById('rawRefsTextarea');
    const btnSaveRefs = document.getElementById('btnSaveRefs');
    const btnCancelRefEditor = document.getElementById('btnCancelRefEditor');
    const btnResetRefsDefault = document.getElementById('btnResetRefsDefault');

    // Sites Inline DOM Elements
    const heroSitesCount = document.getElementById('heroSitesCount');
    const quickSiteBadge = document.getElementById('quickSiteBadge');
    const inlineAddUrl = document.getElementById('inlineAddUrl');
    const btnInlineAdd = document.getElementById('btnInlineAdd');
    const btnToggleEditor = document.getElementById('btnToggleEditor');
    const inlineEditorContainer = document.getElementById('inlineEditorContainer');
    const rawSitesTextarea = document.getElementById('rawSitesTextarea');
    const btnSaveRawSites = document.getElementById('btnSaveRawSites');
    const btnCancelEditor = document.getElementById('btnCancelEditor');
    const btnResetToGdoc = document.getElementById('btnResetToGdoc');
    const btnSelectAll = document.getElementById('btnSelectAll');
    const btnDeselectAll = document.getElementById('btnDeselectAll');
    const siteFilterInput = document.getElementById('siteFilterInput');
    const quickSiteChips = document.getElementById('quickSiteChips');

    // Modal DOM Elements
    const sitesModal = document.getElementById('sitesModal');
    const btnOpenSitesModal = document.getElementById('btnOpenSitesModal');
    const btnCloseSitesModal = document.getElementById('btnCloseSitesModal');
    const btnCloseModalFooter = document.getElementById('btnCloseModalFooter');
    const headerSiteCountBadge = document.getElementById('headerSiteCountBadge');
    const modalSiteCount = document.getElementById('modalSiteCount');
    const sitesTableBody = document.getElementById('sitesTableBody');
    
    // Tab switching
    const tabBtnList = document.getElementById('tabBtnList');
    const tabBtnAdd = document.getElementById('tabBtnAdd');
    const tabBtnBulk = document.getElementById('tabBtnBulk');
    const tabContentList = document.getElementById('tabContentList');
    const tabContentAdd = document.getElementById('tabContentAdd');
    const tabContentBulk = document.getElementById('tabContentBulk');

    const addSiteForm = document.getElementById('addSiteForm');
    const btnRunBulkImport = document.getElementById('btnRunBulkImport');
    const bulkImportTextarea = document.getElementById('bulkImportTextarea');

    // Initialize
    
        // --- PROTECTED MARKETPLACES 1-CLICK LAUNCHPAD DYNAMIC UPDATER ---
    function updateProtectedLaunchpad(query) {
      const searchInputEl = document.getElementById('searchInput');
      const activeQ = (query || (searchInputEl ? searchInputEl.value : '') || '').trim();
      const badge = document.getElementById('launchpadActiveQueryBadge');
      if (badge) {
        badge.textContent = activeQ ? `Query: ${activeQ}` : 'Active Query: All Markets';
      }
      
      const qEncoded = encodeURIComponent(activeQ || 'Rolex');
      const qPlus = encodeURIComponent(activeQ || 'Rolex').replace(/%20/g, '+');

      const btnC24 = document.getElementById('lpBtnChrono24');
      if (btnC24) btnC24.href = `https://www.chrono24.com/search/index.htm?query=${qEncoded}&dosearch=true`;

      const btnRF = document.getElementById('lpBtnRolexForums');
      if (btnRF) btnRF.href = `https://www.google.com/search?q=site:rolexforums.com+${encodeURIComponent('"' + (activeQ || 'Rolex') + '"')}`;

      const btnWC = document.getElementById('lpBtnWatchCharts');
      if (btnWC) btnWC.href = `https://watchcharts.com/watches?keyword=${qEncoded}`;

      const btnWP = document.getElementById('lpBtnWatchPatrol');
      if (btnWP) btnWP.href = `https://www.watchpatrol.net/?query=${qEncoded}`;
    }

    // Collector Quick Filter DOM Elements
    const filterPricedOnly = document.getElementById('filterPricedOnly');
    const filterBoxPapers = document.getElementById('filterBoxPapers');
    const filterDeduplicate = document.getElementById('filterDeduplicate');
    const filterMinPrice = document.getElementById('filterMinPrice');
    const filterMaxPrice = document.getElementById('filterMaxPrice');
    const btnResetResultFilters = document.getElementById('btnResetResultFilters');
    const btnClearHistory = document.getElementById('btnClearHistory');

    async function init() {
      applySavedUiPrefs();
      renderRecentSearches();
      fetchVersion();
      await fetchSites();
      await fetchReferences();
      setupEventListeners();
    }

    async function fetchVersion() {
      try {
        const res = await fetch('/api/version', { credentials: 'same-origin' });
        if (res.ok) {
          const data = await res.json();
          const badge = document.getElementById('headerVersionBadge');
          if (badge && data) {
            badge.textContent = `v${data.version || '2.7.1'} • ${data.revision || 'live'}`;
            badge.title = `Cloud Run Service: ${data.service || 'watch-finder'} | Revision: ${data.revision || 'live'}`;
          }
        }
      } catch (err) {
        console.error('Failed to fetch version info:', err);
      }
    }

    async function fetchSites() {
      try {
        const res = await fetch('/api/sites', { credentials: 'same-origin' });
        const data = await res.json();
        currentSites = Array.isArray(data) ? data : (data.sites || []);
        currentSites.sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: 'base', numeric: true }));
        updateSitesUI();
        updateProtectedLaunchpad('');
      } catch (err) {
        console.error('Failed to load sites:', err);
      }
    }

    async function fetchReferences() {
      try {
        const res = await fetch('/api/references');
        const data = await res.json();
        currentReferences = Array.isArray(data) ? data : (data.references || []);
        // Default: start with all references deselected
        selectedReferences = new Set();
        updateReferencesUI();
      } catch (err) {
        console.error('Failed to load references:', err);
      }
    }

    const refFilterInput = document.getElementById('refFilterInput');

    function updateReferencesUI() {
      const total = currentReferences.length;
      const selectedCount = selectedReferences.size;
      
      refSelectionBadge.textContent = `${selectedCount} of ${total} active`;
      btnSearchSelectedText.textContent = `Search Active References (${selectedCount})`;
      btnSearchSelectedRefs.disabled = selectedCount === 0;
      btnSearchSelectedRefs.classList.toggle('opacity-50', selectedCount === 0);
      btnSearchSelectedRefs.classList.toggle('cursor-not-allowed', selectedCount === 0);

      referencesChipsContainer.innerHTML = '';

      // Update Filter by Ref select
      const currentSelectedRef = filterRefSelect.value;
      filterRefSelect.innerHTML = '<option value="all">All References</option>';

      const filterText = (refFilterInput ? refFilterInput.value || '' : '').toLowerCase();

      currentReferences.forEach(ref => {
        const opt = document.createElement('option');
        opt.value = ref;
        opt.textContent = `Ref: ${ref}`;
        filterRefSelect.appendChild(opt);

        if (filterText && !ref.toLowerCase().includes(filterText)) {
          return;
        }

        const isSelected = selectedReferences.has(ref);

        const chip = document.createElement('div');
        chip.className = `group px-2 py-0.5 rounded-lg text-[11px] font-mono font-medium flex items-center gap-1.5 transition cursor-pointer select-none ${
          isSelected 
            ? 'bg-amber-500/20 text-amber-300 border border-amber-500/30 hover:bg-amber-500/30' 
            : 'bg-slate-800/40 text-slate-500 border border-slate-700/40 hover:text-slate-300'
        }`;
        
        const safeRef = escapeHtml(ref);
        chip.innerHTML = `
          <i class="fa-solid ${isSelected ? 'fa-circle-check text-amber-400' : 'fa-circle text-slate-600'} text-[9px]"></i>
          <span>${safeRef}</span>
          <div class="flex items-center gap-1 pl-1 border-l border-slate-700/60 ml-0.5" onclick="event.stopPropagation()">
            <button type="button" class="btn-single-search text-slate-500 hover:text-amber-300 p-0.5 transition" title="Search single reference: ${safeRef}">
              <i class="fa-solid fa-magnifying-glass text-[9px]"></i>
            </button>
            <button type="button" class="btn-remove-ref text-slate-500 hover:text-rose-400 p-0.5 transition" title="Delete reference">
              <i class="fa-solid fa-xmark text-[9px]"></i>
            </button>
          </div>
        `;

        // Click anywhere on chip to toggle selection (mimicking websites chips)
        chip.addEventListener('click', () => {
          if (selectedReferences.has(ref)) {
            selectedReferences.delete(ref);
          } else {
            selectedReferences.add(ref);
          }
          updateReferencesUI();
        });

        // 1-Click Search single ref
        chip.querySelector('.btn-single-search').addEventListener('click', (e) => {
          e.stopPropagation();
          searchInput.value = ref;
          btnClearSearch.classList.remove('hidden');
          executeSearch(ref);
        });

        // Delete ref
        chip.querySelector('.btn-remove-ref').addEventListener('click', (e) => {
          e.stopPropagation();
          deleteRef(ref);
        });

        referencesChipsContainer.appendChild(chip);
      });

      filterRefSelect.value = currentSelectedRef || 'all';
    }

    async function deleteRef(ref) {
      if (!confirm(`Remove "${ref}" from your watchlist?`)) return;
      try {
        const res = await fetch('/api/references/delete', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ reference: ref })
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          throw new Error(err.detail || `HTTP ${res.status}`);
        }
        const data = await res.json();
        currentReferences = Array.isArray(data) ? data : (data.references || currentReferences.filter(r => r !== ref));
        selectedReferences.delete(ref);
        updateReferencesUI();
        showToast(`Removed "${ref}" from watchlist.`, 'info');
      } catch (err) {
        console.error('Failed to delete reference:', err);
        showToast(`Failed to delete reference: ${err.message}`, 'error');
      }
    }

    function updateSitesUI() {
      const total = currentSites.length;
      const enabledCount = currentSites.filter(s => s.enabled).length;
      headerSiteCountBadge.textContent = `${enabledCount}/${total}`;
      heroSitesCount.textContent = enabledCount;
      quickSiteBadge.textContent = `${enabledCount} of ${total} active`;
      modalSiteCount.textContent = total;

      const selectedFilter = filterStoreSelect.value;
      filterStoreSelect.innerHTML = '<option value="all">All Websites</option>';
      currentSites.forEach(s => {
        const opt = document.createElement('option');
        opt.value = s.name;
        opt.textContent = s.name;
        filterStoreSelect.appendChild(opt);
      });
      filterStoreSelect.value = selectedFilter || 'all';

      renderQuickChips();
      renderSitesTable();
    }

    function renderQuickChips() {
      quickSiteChips.innerHTML = '';
      const filterText = (siteFilterInput.value || '').toLowerCase();
      
      currentSites.forEach(s => {
        if (filterText && !s.name.toLowerCase().includes(filterText) && !s.url.toLowerCase().includes(filterText)) {
          return;
        }

        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = `px-2 py-0.5 rounded-lg text-[11px] font-medium flex items-center gap-1 transition ${
          s.enabled 
            ? 'bg-amber-500/20 text-amber-300 border border-amber-500/30 hover:bg-amber-500/30' 
            : 'bg-slate-800/40 text-slate-500 border border-slate-700/40 hover:text-slate-300'
        }`;
        chip.innerHTML = `
          <i class="fa-solid ${s.enabled ? 'fa-circle-check text-amber-400' : 'fa-circle text-slate-600'} text-[9px]"></i>
          <span>${escapeHtml(s.name)}</span>
        `;
        chip.addEventListener('click', () => toggleSiteStatus(s.id, !s.enabled));
        quickSiteChips.appendChild(chip);
      });
    }

    function renderSitesTable() {
      sitesTableBody.innerHTML = '';
      const modalFilterInput = document.getElementById('modalSiteFilterInput');
      const modalFilteredCount = document.getElementById('modalFilteredCount');
      const q = (modalFilterInput ? modalFilterInput.value || '' : '').trim().toLowerCase();

      const visibleSites = q
        ? currentSites.filter(s =>
            (s.name || '').toLowerCase().includes(q) ||
            (s.url || '').toLowerCase().includes(q) ||
            (s.category || '').toLowerCase().includes(q)
          )
        : currentSites;

      if (modalFilteredCount) {
        modalFilteredCount.textContent = q
          ? `Showing ${visibleSites.length} of ${currentSites.length} sites`
          : `${currentSites.length} sites`;
      }

      visibleSites.forEach(site => {
        const tr = document.createElement('tr');
        tr.className = 'hover:bg-slate-800/40 transition';
        const safeUrl = safeHttpUrl(site.url);
        tr.innerHTML = `
          <td class="py-3 px-4">
            <input type="checkbox" ${site.enabled ? 'checked' : ''} class="site-toggle-cb rounded bg-slate-800 border-slate-700 text-amber-500 focus:ring-amber-500 h-4 w-4">
          </td>
          <td class="py-3 px-4 font-semibold text-white">${escapeHtml(site.name)}</td>
          <td class="py-3 px-4 font-mono text-[11px] text-slate-400">
            <a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer" class="hover:text-amber-400 flex items-center gap-1">
              <span>${escapeHtml(site.url)}</span>
              <i class="fa-solid fa-arrow-up-right-from-square text-[9px]"></i>
            </a>
          </td>
          <td class="py-3 px-4"><span class="px-2 py-0.5 rounded bg-slate-800 text-slate-300 text-[10px]">${escapeHtml(site.category || 'Dealer')}</span></td>
          <td class="py-3 px-4 text-right">
            <button type="button" class="site-delete-btn text-rose-400 hover:text-rose-300 p-1 rounded hover:bg-rose-500/10 transition" title="Delete Website">
              <i class="fa-solid fa-trash-can"></i>
            </button>
          </td>
        `;
        tr.querySelector('.site-toggle-cb').addEventListener('change', (e) => toggleSiteStatus(site.id, e.target.checked));
        tr.querySelector('.site-delete-btn').addEventListener('click', () => deleteSite(site.id));
        sitesTableBody.appendChild(tr);
      });
    }

    async function toggleSiteStatus(siteId, enabled) {
      try {
        await fetch(`/api/sites/${siteId}/toggle`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ enabled })
        });
        const site = currentSites.find(s => s.id === siteId);
        if (site) site.enabled = enabled;
        updateSitesUI();
        updateProtectedLaunchpad('');
      } catch (err) {
        console.error('Failed to toggle site:', err);
      }
    }

    async function deleteSite(siteId) {
      if (!confirm('Are you sure you want to remove this website from your search list?')) return;
      try {
        await fetch(`/api/sites/${siteId}`, { method: 'DELETE' });
        currentSites = currentSites.filter(s => s.id !== siteId);
        updateSitesUI();
        updateProtectedLaunchpad('');
      } catch (err) {
        console.error('Failed to delete site:', err);
      }
    }

    // Stop Search Execution
    
    
    function updateSitePillState(pill, site, matchCount, statusInfo, activeQuery = '', isPulse = false) {
      if (!pill || !site) return;
      const safeName = escapeHtml(site.name || 'Store');
      const status = statusInfo ? statusInfo.status : 'success';
      const errMsg = statusInfo ? statusInfo.error : '';

      if (matchCount > 0) {
        pill.className = `px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-950/80 border border-emerald-500/60 text-emerald-300 flex items-center gap-1.5 shadow-sm shadow-emerald-500/20 cursor-pointer hover:bg-emerald-900/80 transition${isPulse ? ' animate-pulse' : ''}`;
        pill.title = `${site.name}: ${matchCount} match(es) — click to filter results`;
        pill.innerHTML = `<i class="fa-solid fa-check text-emerald-400"></i><span>${safeName}</span><span class="bg-emerald-500 text-slate-950 text-[10px] font-extrabold px-1.5 py-0.2 rounded-full">${matchCount}</span>`;
        pill.onclick = () => {
          if (filterStoreSelect) {
            filterStoreSelect.value = site.name;
            renderResults();
          }
        };
      } else if (status === 'blocked') {
        const directUrl = buildDealerDirectSearchUrl(site, activeQuery);
        pill.className = 'px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-amber-950/50 border border-amber-500/40 text-amber-300/90 flex items-center gap-1.5 cursor-pointer hover:bg-amber-900/50 transition';
        pill.title = `${site.name}: ${errMsg || 'Blocked by bot firewall'} — click to search directly in browser`;
        pill.innerHTML = `<i class="fa-solid fa-shield-halved text-amber-400 text-[9px]"></i><span>${safeName}</span><i class="fa-solid fa-arrow-up-right-from-square text-[8px] opacity-70"></i>`;
        pill.onclick = () => {
          if (directUrl && directUrl !== '#') window.open(directUrl, '_blank', 'noopener,noreferrer');
        };
      } else if (status === 'timeout' || status === 'error') {
        const directUrl = buildDealerDirectSearchUrl(site, activeQuery);
        pill.className = 'px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-rose-950/40 border border-rose-500/35 text-rose-300/80 flex items-center gap-1.5 cursor-pointer hover:bg-rose-900/40 transition';
        pill.title = `${site.name}: ${errMsg || status} — click to open directly`;
        pill.innerHTML = `<i class="fa-solid fa-triangle-exclamation text-rose-400 text-[9px]"></i><span>${safeName}</span>`;
        pill.onclick = () => {
          if (directUrl && directUrl !== '#') window.open(directUrl, '_blank', 'noopener,noreferrer');
        };
      } else {
        pill.className = 'px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-slate-900/60 border border-slate-800 text-slate-500 flex items-center gap-1.5';
        pill.title = `${site.name}: No matches found`;
        pill.innerHTML = `<i class="fa-solid fa-circle-dot text-slate-600 text-[9px]"></i><span>${safeName}</span>`;
        pill.onclick = null;
      }
    }

    const pendingPillUpdates = new Map();
    let pillUpdateRafId = null;

    function flushPendingPillUpdates() {
      pillUpdateRafId = null;
      if (pendingPillUpdates.size === 0) return;
      pendingPillUpdates.forEach((args) => {
        const pill = args.pill || document.getElementById(`pill-${args.siteId}`);
        if (pill) {
          updateSitePillState(pill, args.site, args.matchCount, args.statusInfo, args.activeQuery, args.isPulse);
        }
      });
      pendingPillUpdates.clear();
    }

    function scheduleSitePillUpdate(pill, site, matchCount, statusInfo, activeQuery = '', isPulse = false) {
      if (!site || !site.id) return;
      pendingPillUpdates.set(site.id, { pill, siteId: site.id, site, matchCount, statusInfo, activeQuery, isPulse });
      if (!pillUpdateRafId) {
        pillUpdateRafId = requestAnimationFrame(flushPendingPillUpdates);
      }
    }

    function finalizeSitePills(siteMatchesMap, siteStatusMap = {}, activeQuery = '') {
      if (pillUpdateRafId) {
        cancelAnimationFrame(pillUpdateRafId);
        pillUpdateRafId = null;
      }
      pendingPillUpdates.clear();
      if (!sitePillsContainer) return;
      const enabledSites = currentSites.filter(s => s.enabled);
      
      enabledSites.forEach(s => {
        const pill = document.getElementById(`pill-${s.id}`);
        if (!pill) return;
        const matchCount = siteMatchesMap ? (siteMatchesMap[s.id] || 0) : 0;
        const statusInfo = siteStatusMap ? siteStatusMap[s.id] : null;
        updateSitePillState(pill, s, matchCount, statusInfo, activeQuery, false);
      });
    }

    function stopSearch() {
      if (searchAbortController) {
        searchAbortController.abort();
        searchAbortController = null;
      }
      if (pillUpdateRafId) {
        cancelAnimationFrame(pillUpdateRafId);
        pillUpdateRafId = null;
      }
      pendingPillUpdates.clear();
      
      clearInterval(timerInterval);
      isSearching = false;
      isBatchRunning = false;
      
      btnSearch.classList.remove('hidden');
      btnStopSearch.classList.add('hidden');
      btnStatusStopSearch.classList.add('hidden');
      document.getElementById('searchSpinner').classList.add('hidden');
    }

    // Shared SSE stream reader for both single and batch searches
    async function streamQuerySse(query, signal, onSiteResult) {
      const res = await fetch(`/api/search/stream?query=${encodeURIComponent(query)}`, {
        credentials: 'same-origin',
        signal
      });
      if (!res.ok) {
        throw new Error(`Server returned HTTP ${res.status}`);
      }
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const chunks = buffer.split('\n\n');
        buffer = chunks.pop();

        for (const chunk of chunks) {
          const lines = chunk.split('\n');
          for (const line of lines) {
            if (!line.startsWith('data: ')) continue;
            try {
              const event = JSON.parse(line.slice(6));
              if (event.type === 'site_result' && event.data) {
                onSiteResult(event.data);
              }
            } catch (err) {
              console.error('SSE Chunk parse error:', err);
            }
          }
        }
      }
    }

    // Single Query Execution
    async function executeSearch(query) {
      if (!query) return;
      recordRecentSearch(query);
      updateProtectedLaunchpad(query);
      if (isSearching || isBatchRunning) {
        stopSearch();
      }

      isSearching = true;
      isBatchRunning = false;
      searchAbortController = new AbortController();

      btnSearch.classList.add('hidden');
      btnStopSearch.classList.remove('hidden');
      btnStatusStopSearch.classList.remove('hidden');
      document.getElementById('searchSpinner').classList.remove('hidden');

      emptyState.classList.add('hidden');
      noMatchesState.classList.add('hidden');
      searchStatusSection.classList.remove('hidden');
      resultsGrid.innerHTML = '';
      if (resultsTableBody) resultsTableBody.innerHTML = '';
      if (marketSnapshotBar) marketSnapshotBar.classList.add('hidden');
      currentResults = [];
      totalMatchesBadge.textContent = '0';
      if (filterRefSelect) filterRefSelect.value = 'all';
      if (filterStoreSelect) filterStoreSelect.value = 'all';

      const enabledSites = currentSites.filter(s => s.enabled);
      searchStatusText.textContent = `Searching ${enabledSites.length} websites in parallel for "${query}"...`;
      resultsSummaryText.textContent = `Searching ${enabledSites.length} websites...`;

      sitePillsContainer.innerHTML = '';
      const pillFrag = document.createDocumentFragment();
      const pillsById = {};
      enabledSites.forEach(s => {
        const pill = document.createElement('div');
        pill.id = `pill-${s.id}`;
        pill.className = 'px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-slate-900/60 border border-slate-800 text-slate-400 flex items-center gap-1.5 transition-all';
        pill.innerHTML = `<span class="w-1.5 h-1.5 rounded-full bg-slate-600"></span><span>${escapeHtml(s.name)}</span>`;
        pillsById[s.id] = pill;
        pillFrag.appendChild(pill);
      });
      sitePillsContainer.appendChild(pillFrag);

      searchStartTime = Date.now();
      timerInterval = setInterval(() => {
        const elapsed = ((Date.now() - searchStartTime) / 1000).toFixed(1);
        searchTimer.textContent = `${elapsed}s`;
      }, 100);

      const siteMatchesMap = {};
      const siteStatusMap = {};
      const sitesById = Object.fromEntries(enabledSites.map(s => [s.id, s]));

      try {
        await streamQuerySse(query, searchAbortController.signal, (sr) => {
          const matches = (sr.products || []).length;
          const pill = pillsById[sr.site_id] || document.getElementById(`pill-${sr.site_id}`);
          const siteObj = sitesById[sr.site_id] || { id: sr.site_id, name: sr.site_name, url: sr.site_url };
          siteStatusMap[sr.site_id] = { status: sr.status || 'success', error: sr.error || '' };

          if (matches > 0) {
            siteMatchesMap[sr.site_id] = matches;
            scheduleSitePillUpdate(pill, siteObj, matches, siteStatusMap[sr.site_id], query, true);
            sr.products.forEach(p => {
              p.matched_reference = query;
              p.site_name = sr.site_name;
              p.site_url = sr.site_url;
              currentResults.push(p);
              appendResultCard(p, query);
            });
            totalMatchesBadge.textContent = currentResults.length;
            resultsSummaryText.textContent = `Streaming results: Found ${currentResults.length} matching items so far...`;
          } else if (pill) {
            scheduleSitePillUpdate(pill, siteObj, 0, siteStatusMap[sr.site_id], query, false);
          }
        });

        clearInterval(timerInterval);
        const finalElapsed = ((Date.now() - searchStartTime) / 1000).toFixed(1);
        searchTimer.textContent = `${finalElapsed}s`;
        const blockedCount = Object.values(siteStatusMap).filter(st => st.status === 'blocked').length;
        const blockedNote = blockedCount > 0 ? ` <span class="text-amber-400/90 text-xs font-medium ml-2">• <i class="fa-solid fa-shield-halved"></i> ${blockedCount} firewall-blocked (click amber pills to open directly)</span>` : '';
        resultsSummaryText.textContent = `Found ${currentResults.length} matching items across ${enabledSites.length} websites in ${finalElapsed}s for "${query}"`;
        searchStatusText.innerHTML = `<span class="text-emerald-400 font-bold"><i class="fa-solid fa-check-circle"></i> Search Complete!</span> Found ${currentResults.length} matching watch listings.${blockedNote}`;
        populateFilterDropdowns();
        // Auto-apply saved sort order & collector filters now that streaming is complete
        renderResults(query);
      } catch (e) {
        if (e.name !== 'AbortError') {
          console.error('Search error:', e);
          showToast('Search encountered an error: ' + e.message, 'error');
        }
      } finally {
        isSearching = false;
        searchAbortController = null;
        btnSearch.classList.remove('hidden');
        btnStopSearch.classList.add('hidden');
        btnStatusStopSearch.classList.add('hidden');
        document.getElementById('searchSpinner').classList.add('hidden');
        finalizeSitePills(siteMatchesMap, siteStatusMap, query);
      }
    }

    // Batch Search Execution for Selected References (Full SSE Streaming)
    async function executeSelectedBatchSearch() {
      const selectedList = Array.from(selectedReferences);
      if (selectedList.length === 0) {
        showToast('Select at least one watch reference from your watchlist first.', 'warning');
        return;
      }

      if (isSearching || isBatchRunning) {
        stopSearch();
      }

      isBatchRunning = true;
      isSearching = false;
      searchAbortController = new AbortController();

      btnSearch.classList.add('hidden');
      btnStopSearch.classList.remove('hidden');
      btnStatusStopSearch.classList.remove('hidden');
      document.getElementById('searchSpinner').classList.remove('hidden');

      emptyState.classList.add('hidden');
      noMatchesState.classList.add('hidden');
      searchStatusSection.classList.remove('hidden');
      resultsGrid.innerHTML = '';
      if (resultsTableBody) resultsTableBody.innerHTML = '';
      if (marketSnapshotBar) marketSnapshotBar.classList.add('hidden');
      currentResults = [];
      totalMatchesBadge.textContent = '0';
      if (filterRefSelect) filterRefSelect.value = 'all';
      if (filterStoreSelect) filterStoreSelect.value = 'all';

      const enabledSites = currentSites.filter(s => s.enabled);
      const totalRefs = selectedList.length;
      const siteCumulativeMatches = {};
      const siteStatusMap = {};
      const sitesById = Object.fromEntries(enabledSites.map(s => [s.id, s]));

      sitePillsContainer.innerHTML = '';
      const batchPillFrag = document.createDocumentFragment();
      const pillsById = {};
      enabledSites.forEach(s => {
        const pill = document.createElement('div');
        pill.id = `pill-${s.id}`;
        pill.className = 'px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-slate-900/60 border border-slate-800 text-slate-400 flex items-center gap-1.5 transition-all';
        pill.innerHTML = `<span class="w-1.5 h-1.5 rounded-full bg-slate-600"></span><span>${escapeHtml(s.name)}</span>`;
        pillsById[s.id] = pill;
        batchPillFrag.appendChild(pill);
      });
      sitePillsContainer.appendChild(batchPillFrag);

      searchStartTime = Date.now();
      timerInterval = setInterval(() => {
        const elapsed = ((Date.now() - searchStartTime) / 1000).toFixed(1);
        searchTimer.textContent = `${elapsed}s`;
      }, 100);

      try {
        // Pipeline up to 2 references concurrently; shared root refs (e.g. 5230G-001 & 5230G-014) coalesce on backend
        const batchConcurrency = Math.min(2, totalRefs);
        let nextRefIdx = 0;
        let completedRefs = 0;
        const activeRefs = new Set();

        const updateBatchStatus = () => {
          const activeHtml = Array.from(activeRefs)
            .map(r => `<span class="font-mono font-bold text-white bg-slate-800 px-2 py-0.5 rounded">${escapeHtml(r)}</span>`)
            .join(' ');
          searchStatusText.innerHTML = `Streaming Watchlist (<strong class="text-amber-400">${completedRefs}/${totalRefs}</strong> done): ${activeHtml || ''} across ${enabledSites.length} websites...`;
          resultsSummaryText.textContent = `Streaming ${completedRefs}/${totalRefs} references complete... (${currentResults.length} matches found so far)`;
        };

        const runWorker = async () => {
          while (isBatchRunning) {
            const myIdx = nextRefIdx++;
            if (myIdx >= totalRefs) break;
            const ref = selectedList[myIdx];
            activeRefs.add(ref);
            updateProtectedLaunchpad(ref);
            updateBatchStatus();

            try {
              await streamQuerySse(ref, searchAbortController.signal, (sr) => {
                const siteMatches = (sr.products || []).length;
                const siteObj = sitesById[sr.site_id] || { id: sr.site_id, name: sr.site_name, url: sr.site_url };
                if (sr.status && sr.status !== 'success') {
                  siteStatusMap[sr.site_id] = { status: sr.status, error: sr.error || '' };
                } else if (!siteStatusMap[sr.site_id]) {
                  siteStatusMap[sr.site_id] = { status: 'success', error: '' };
                }
                if (siteMatches > 0) {
                  siteCumulativeMatches[sr.site_id] = (siteCumulativeMatches[sr.site_id] || 0) + siteMatches;
                  sr.products.forEach(p => {
                    p.matched_reference = ref;
                    p.site_name = sr.site_name;
                    p.site_url = sr.site_url;
                    currentResults.push(p);
                    appendResultCard(p, `Watchlist (${totalRefs} refs)`);
                  });
                  totalMatchesBadge.textContent = currentResults.length;
                  resultsSummaryText.textContent = `Streaming ${completedRefs}/${totalRefs} references complete... (${currentResults.length} matches found so far)`;
                }
                const pill = pillsById[sr.site_id] || document.getElementById(`pill-${sr.site_id}`);
                if (pill) {
                  scheduleSitePillUpdate(pill, siteObj, siteCumulativeMatches[sr.site_id] || 0, siteStatusMap[sr.site_id], ref, siteMatches > 0);
                }
              });
            } finally {
              activeRefs.delete(ref);
              completedRefs++;
              if (isBatchRunning) updateBatchStatus();
            }
          }
        };

        await Promise.all(Array.from({ length: batchConcurrency }, () => runWorker()));

        clearInterval(timerInterval);
        const finalElapsed = ((Date.now() - searchStartTime) / 1000).toFixed(1);
        searchTimer.textContent = `${finalElapsed}s`;
        const blockedCount = Object.values(siteStatusMap).filter(st => st.status === 'blocked').length;
        const blockedNote = blockedCount > 0 ? ` <span class="text-amber-400/90 text-xs font-medium ml-2">• <i class="fa-solid fa-shield-halved"></i> ${blockedCount} firewall-blocked</span>` : '';
        searchStatusText.innerHTML = `<span class="text-emerald-400 font-bold"><i class="fa-solid fa-check-circle"></i> Batch Search Complete!</span> Found ${currentResults.length} matches across ${totalRefs} selected references in ${finalElapsed}s.${blockedNote}`;
        resultsSummaryText.textContent = `Found ${currentResults.length} matching items across ${totalRefs} references in ${finalElapsed}s`;

        populateFilterDropdowns();
        renderResults(`Watchlist (${totalRefs} refs)`);
      } catch (e) {
        if (e.name !== 'AbortError') {
          console.error('Batch search error:', e);
          showToast('Batch search error: ' + e.message, 'error');
        }
      } finally {
        isBatchRunning = false;
        searchAbortController = null;
        btnSearch.classList.remove('hidden');
        btnStopSearch.classList.add('hidden');
        btnStatusStopSearch.classList.add('hidden');
        document.getElementById('searchSpinner').classList.add('hidden');
        finalizeSitePills(siteCumulativeMatches, siteStatusMap, selectedList[0] || '');
      }
    }

    function populateFilterDropdowns() {
      // 1. Populate Store Filter with matching stores
      const storeCounts = {};
      currentResults.forEach(p => {
        const store = p.site_name || 'Dealer';
        storeCounts[store] = (storeCounts[store] || 0) + 1;
      });

      const currentStoreVal = filterStoreSelect ? filterStoreSelect.value : 'all';
      if (filterStoreSelect) {
        filterStoreSelect.innerHTML = '<option value="all">All Websites</option>';
        Object.keys(storeCounts).sort().forEach(store => {
          const opt = document.createElement('option');
          opt.value = store;
          opt.textContent = `${store} (${storeCounts[store]})`;
          filterStoreSelect.appendChild(opt);
        });
        filterStoreSelect.value = storeCounts[currentStoreVal] ? currentStoreVal : 'all';
      }

      // 2. Populate Reference Filter with matching refs (if batch search)
      const refCounts = {};
      currentResults.forEach(p => {
        if (p.matched_reference) {
          refCounts[p.matched_reference] = (refCounts[p.matched_reference] || 0) + 1;
        }
      });

      if (filterRefSelect) {
        const currentRefVal = filterRefSelect.value;
        filterRefSelect.innerHTML = '<option value="all">All References</option>';
        if (Object.keys(refCounts).length > 0) {
          Object.keys(refCounts).sort().forEach(ref => {
            const opt = document.createElement('option');
            opt.value = ref;
            opt.textContent = `${ref} (${refCounts[ref]})`;
            filterRefSelect.appendChild(opt);
          });
          filterRefSelect.value = refCounts[currentRefVal] ? currentRefVal : 'all';
        }
      }
    }

    
// View Switcher State
    let currentViewMode = 'grid'; // 'grid' or 'table'
    const btnViewGrid = document.getElementById('btnViewGrid');
    const btnViewTable = document.getElementById('btnViewTable');
    const resultsTableContainer = document.getElementById('resultsTableContainer');
    const resultsTableBody = document.getElementById('resultsTableBody');
    const marketSnapshotBar = document.getElementById('marketSnapshotBar');

    if (btnViewGrid && btnViewTable) {
      btnViewGrid.addEventListener('click', () => setViewMode('grid'));
      btnViewTable.addEventListener('click', () => setViewMode('table'));
    }

    function setViewMode(mode, persist = true) {
      const changed = currentViewMode !== mode;
      currentViewMode = mode;
      if (mode === 'grid') {
        if (btnViewGrid) btnViewGrid.className = 'px-2.5 py-1 rounded-lg bg-amber-500 text-slate-950 flex items-center gap-1.5 transition font-bold';
        if (btnViewTable) btnViewTable.className = 'px-2.5 py-1 rounded-lg text-slate-400 hover:text-white flex items-center gap-1.5 transition';
        if (resultsGrid) resultsGrid.classList.remove('hidden');
        if (resultsTableContainer) resultsTableContainer.classList.add('hidden');
      } else {
        if (btnViewTable) btnViewTable.className = 'px-2.5 py-1 rounded-lg bg-amber-500 text-slate-950 flex items-center gap-1.5 transition font-bold';
        if (btnViewGrid) btnViewGrid.className = 'px-2.5 py-1 rounded-lg text-slate-400 hover:text-white flex items-center gap-1.5 transition';
        if (resultsGrid) resultsGrid.classList.add('hidden');
        if (resultsTableContainer) resultsTableContainer.classList.remove('hidden');
      }
      if (persist) saveUiPrefs();
      // Lazily populate the newly activated view if we already have search results
      if (changed && currentResults.length > 0) {
        renderResults();
      }
    }

    function extractNumericPrice(priceStr) {
      if (!priceStr || priceStr.toLowerCase().includes('inquire')) return null;
      const clean = priceStr.split('(')[0];
      const match = clean.match(/[\d,]+(?:\.\d{2})?/);
      if (match) {
        const num = parseFloat(match[0].replace(/,/g, ''));
        return isNaN(num) ? null : num;
      }
      return null;
    }

    function copyListingDetails(title, price, store, url, btn) {
      const formatted = `${title} — ${price} at ${store}\n${url}`;
      navigator.clipboard.writeText(formatted).then(() => {
        const originalHtml = btn.innerHTML;
        btn.classList.remove('bg-slate-800', 'text-slate-300');
        btn.classList.add('bg-emerald-600', 'text-white', 'border-emerald-400');
        btn.innerHTML = '<i class="fa-solid fa-check"></i> <span class="text-[11px] font-bold">Copied!</span>';
        setTimeout(() => {
          btn.innerHTML = originalHtml;
          btn.classList.remove('bg-emerald-600', 'text-white', 'border-emerald-400');
          btn.classList.add('bg-slate-800', 'text-slate-300');
        }, 2000);
      }).catch(err => {
        console.error('Clipboard error:', err);
      });
    }

    function updateMarketSnapshot(items, activeQuery = '') {
      if (!marketSnapshotBar) return;
      const pricedItems = items.map(p => ({
        ...p,
        numericPrice: extractNumericPrice(p.price)
      })).filter(p => p.numericPrice !== null && p.numericPrice > 300);

      if (pricedItems.length === 0) {
        marketSnapshotBar.classList.add('hidden');
        return;
      }

      marketSnapshotBar.classList.remove('hidden');
      pricedItems.sort((a, b) => a.numericPrice - b.numericPrice);

      const lowest = pricedItems[0];
      const highest = pricedItems[pricedItems.length - 1];
      const medianIndex = Math.floor(pricedItems.length / 2);
      const median = pricedItems.length % 2 === 0
        ? (pricedItems[medianIndex - 1].numericPrice + pricedItems[medianIndex].numericPrice) / 2
        : pricedItems[medianIndex].numericPrice;

      const uniqueStores = new Set(items.map(p => p.site_name || 'Dealer')).size;

      const qEl = document.getElementById('marketSnapshotQuery');
      if (qEl && activeQuery) {
        qEl.textContent = `Market Intelligence for "${activeQuery}"`;
      }

      document.getElementById('statLowestPrice').textContent = `$${lowest.numericPrice.toLocaleString()}`;
      document.getElementById('statLowestDealer').textContent = lowest.site_name || 'Dealer';

      document.getElementById('statMedianPrice').textContent = `$${Math.round(median).toLocaleString()}`;

      document.getElementById('statHighestPrice').textContent = `$${highest.numericPrice.toLocaleString()}`;
      document.getElementById('statHighestDealer').textContent = highest.site_name || 'Dealer';

      document.getElementById('statTotalPriced').textContent = `${pricedItems.length} priced`;
      document.getElementById('statDealersCount').textContent = `across ${uniqueStores} dealers`;
    }

    function createCardElement(p) {
      const card = document.createElement('div');
      card.className = 'glass-card rounded-2xl overflow-hidden flex flex-col justify-between hover:border-amber-500/40 transition hover:shadow-xl group animate-fade-in';
      
      const scorePercent = Math.round((p.score || 0.8) * 100);
      const scoreBadgeColor = scorePercent >= 90 ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30' : 'bg-amber-500/20 text-amber-300 border-amber-500/30';
      const safeTitle = escapeHtml(p.title || 'Watch Listing');
      const safeSiteName = escapeHtml(p.site_name || 'Dealer');
      const safeRef = escapeHtml(p.matched_reference || '');
      const safeVendor = escapeHtml(p.vendor || '');
      const safePrice = escapeHtml(p.price || 'Inquire');
      const safeUrl = escapeHtml(safeHttpUrl(p.url));
      const safeImg = p.image ? escapeHtml(safeHttpUrl(p.image)) : '';

      const imageHtml = safeImg && safeImg !== '#'
        ? `<div class="w-full h-48 bg-slate-900 overflow-hidden relative"><img src="${safeImg}" alt="${safeTitle}" loading="lazy" decoding="async" class="w-full h-full object-contain p-2 group-hover:scale-105 transition duration-300" onerror="this.parentElement.style.display='none'"></div>`
        : `<div class="w-full h-24 bg-gradient-to-br from-slate-900 to-slate-950 flex items-center justify-center text-slate-700 text-3xl"><i class="fa-solid fa-clock"></i></div>`;

      card.innerHTML = `
        <div>
          ${imageHtml}
          <div class="p-5 flex flex-col gap-2">
            <div class="flex items-center justify-between gap-2">
              <span class="text-[11px] font-bold text-amber-400 tracking-wider uppercase">${safeSiteName}</span>
              <span class="px-2 py-0.5 rounded-full text-[10px] font-bold border ${scoreBadgeColor}">${scorePercent}% Match</span>
            </div>

            ${safeRef ? `
              <div class="self-start">
                <span class="px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 font-mono text-[10px] font-bold border border-amber-500/30 flex items-center gap-1">
                  <i class="fa-solid fa-tag text-[8px]"></i> Ref: ${safeRef}
                </span>
              </div>
            ` : ''}
            
            <h4 class="text-sm font-bold text-white line-clamp-2 hover:text-amber-300 transition" title="${safeTitle}">
              <a href="${safeUrl}" target="_blank" rel="noopener noreferrer">${safeTitle}</a>
            </h4>
            
            ${safeVendor ? `<span class="text-xs text-slate-400">Maker: <strong class="text-slate-300">${safeVendor}</strong></span>` : ''}
          </div>
        </div>

        <div class="p-5 pt-0 border-t border-slate-800/40 mt-3 flex items-center justify-between gap-2">
          <div class="flex flex-col">
            <span class="text-[10px] text-slate-500 font-medium uppercase tracking-wider">Price</span>
            <span class="text-base font-extrabold text-amber-400 font-mono">${safePrice}</span>
          </div>
          <div class="flex items-center gap-1.5">
            <button type="button" class="btn-copy-card px-2.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-bold transition flex items-center gap-1.5 border border-slate-700/60" title="1-Click Copy Listing Summary">
              <i class="fa-solid fa-copy text-amber-400"></i>
              <span class="text-[11px]">Copy</span>
            </button>
            <a href="${safeUrl}" target="_blank" rel="noopener noreferrer" class="px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-amber-500 text-slate-300 hover:text-slate-950 text-xs font-bold transition flex items-center gap-1.5 border border-slate-700/60">
              <span>View</span>
              <i class="fa-solid fa-arrow-up-right-from-square text-[10px]"></i>
            </a>
          </div>
        </div>
      `;

      const copyBtn = card.querySelector('.btn-copy-card');
      if (copyBtn) {
        copyBtn.addEventListener('click', () => {
          copyListingDetails(p.title, p.price, p.site_name || 'Dealer', safeHttpUrl(p.url), copyBtn);
        });
      }

      return card;
    }

    function createTableRowElement(p) {
      const tr = document.createElement('tr');
      tr.className = 'hover:bg-slate-900/60 transition';

      const scorePercent = Math.round((p.score || 0.8) * 100);
      const scoreBadgeColor = scorePercent >= 90 ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30' : 'bg-amber-500/20 text-amber-300 border-amber-500/30';
      const safeTitle = escapeHtml(p.title || 'Watch Listing');
      const safeSiteName = escapeHtml(p.site_name || 'Dealer');
      const safeRef = escapeHtml(p.matched_reference || '—');
      const safePrice = escapeHtml(p.price || 'Inquire');
      const safeUrl = escapeHtml(safeHttpUrl(p.url));
      const safeImg = p.image ? escapeHtml(safeHttpUrl(p.image)) : '';

      const imageHtml = safeImg && safeImg !== '#'
        ? `<img src="${safeImg}" alt="${safeTitle}" loading="lazy" class="w-10 h-10 object-contain rounded-lg bg-slate-900 border border-slate-800 p-0.5" onerror="this.style.display='none'">`
        : `<div class="w-10 h-10 rounded-lg bg-slate-900 flex items-center justify-center text-slate-600"><i class="fa-solid fa-clock"></i></div>`;

      tr.innerHTML = `
        <td class="p-3.5 text-center">${imageHtml}</td>
        <td class="p-3.5 font-bold text-white hover:text-amber-300">
          <a href="${safeUrl}" target="_blank" rel="noopener noreferrer" class="line-clamp-1">${safeTitle}</a>
        </td>
        <td class="p-3.5 font-mono text-amber-400 font-semibold">${safeRef}</td>
        <td class="p-3.5 text-slate-300 font-medium">${safeSiteName}</td>
        <td class="p-3.5 font-mono font-extrabold text-amber-400 text-sm whitespace-nowrap">${safePrice}</td>
        <td class="p-3.5 text-center">
          <span class="px-2 py-0.5 rounded-full text-[10px] font-bold border ${scoreBadgeColor}">${scorePercent}%</span>
        </td>
        <td class="p-3.5 text-right whitespace-nowrap">
          <div class="flex items-center justify-end gap-1.5">
            <button type="button" class="btn-copy-row px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-bold transition flex items-center gap-1 border border-slate-700/60" title="1-Click Copy Listing Summary">
              <i class="fa-solid fa-copy text-amber-400"></i>
              <span class="text-[10px]">Copy</span>
            </button>
            <a href="${safeUrl}" target="_blank" rel="noopener noreferrer" class="px-3 py-1 rounded-lg bg-slate-800 hover:bg-amber-500 text-slate-300 hover:text-slate-950 text-xs font-bold transition flex items-center gap-1 border border-slate-700/60">
              <span>View</span>
              <i class="fa-solid fa-arrow-up-right-from-square text-[9px]"></i>
            </a>
          </div>
        </td>
      `;

      const copyBtn = tr.querySelector('.btn-copy-row');
      if (copyBtn) {
        copyBtn.addEventListener('click', () => {
          copyListingDetails(p.title, p.price, p.site_name || 'Dealer', safeHttpUrl(p.url), copyBtn);
        });
      }

      return tr;
    }

    let _snapshotTimer = null;
    let _pendingSnapshotQuery = '';
    function scheduleMarketSnapshotUpdate(activeQuery = '') {
      _pendingSnapshotQuery = activeQuery || _pendingSnapshotQuery;
      if (_snapshotTimer !== null) return;
      _snapshotTimer = setTimeout(() => {
        _snapshotTimer = null;
        updateMarketSnapshot(currentResults, _pendingSnapshotQuery);
      }, 150);
    }

    function appendResultCard(p, activeQuery = '') {
      if (noMatchesState) noMatchesState.classList.add('hidden');
      if (currentViewMode === 'table') {
        if (resultsTableBody) {
          resultsTableBody.appendChild(createTableRowElement(p));
        }
      } else {
        resultsGrid.appendChild(createCardElement(p));
      }
      scheduleMarketSnapshotUpdate(activeQuery);
    }

    const BOX_PAPERS_REGEX = /\b(box\s*(&|and|\+)\s*papers?|full\s*set|complete\s*set|b\s*&\s*p|warranty\s*card|guarantee\s*card|with\s*papers?)\b/i;

    // Unified Sort State (synced between Sort dropdown and clickable Table column headers)
    let activeSortField = 'score';
    let activeSortDir = 'desc';

    function syncSortFromDropdown(val) {
      if (val === 'price_asc') {
        activeSortField = 'price'; activeSortDir = 'asc';
      } else if (val === 'price_desc') {
        activeSortField = 'price'; activeSortDir = 'desc';
      } else if (val === 'store') {
        activeSortField = 'store'; activeSortDir = 'asc';
      } else if (val === 'ref') {
        activeSortField = 'ref'; activeSortDir = 'asc';
      } else {
        activeSortField = 'score'; activeSortDir = 'desc';
      }
    }

    function syncDropdownFromSort() {
      if (!sortSelect) return;
      if (activeSortField === 'price' && activeSortDir === 'asc') sortSelect.value = 'price_asc';
      else if (activeSortField === 'price' && activeSortDir === 'desc') sortSelect.value = 'price_desc';
      else if (activeSortField === 'store' && activeSortDir === 'asc') sortSelect.value = 'store';
      else if (activeSortField === 'ref' && activeSortDir === 'asc') sortSelect.value = 'ref';
      else if (activeSortField === 'score' && activeSortDir === 'desc') sortSelect.value = 'score';
    }

    function updateTableSortIndicators() {
      const headers = document.querySelectorAll('#resultsTableContainer th[data-sort-field]');
      headers.forEach(th => {
        const field = th.getAttribute('data-sort-field');
        const icon = th.querySelector('.sort-icon');
        if (field === activeSortField) {
          th.classList.add('text-amber-300');
          th.setAttribute('aria-sort', activeSortDir === 'asc' ? 'ascending' : 'descending');
          if (icon) {
            icon.className = `fa-solid ${activeSortDir === 'asc' ? 'fa-sort-up' : 'fa-sort-down'} text-amber-400 sort-icon`;
          }
        } else {
          th.classList.remove('text-amber-300');
          th.removeAttribute('aria-sort');
          if (icon) {
            icon.className = 'fa-solid fa-sort text-slate-600 sort-icon';
          }
        }
      });
    }

    function getFilteredAndSortedResults() {
      const filterRef = filterRefSelect ? filterRefSelect.value : 'all';
      const filterStore = filterStoreSelect ? filterStoreSelect.value : 'all';
      const pricedOnly = filterPricedOnly ? filterPricedOnly.checked : false;
      const boxPapersOnly = filterBoxPapers ? filterBoxPapers.checked : false;
      const deduplicate = filterDeduplicate ? filterDeduplicate.checked : false;
      const minPriceVal = filterMinPrice && filterMinPrice.value !== '' ? parseFloat(filterMinPrice.value) : null;
      const maxPriceVal = filterMaxPrice && filterMaxPrice.value !== '' ? parseFloat(filterMaxPrice.value) : null;

      let filtered = [...currentResults];

      if (filterRef !== 'all') {
        filtered = filtered.filter(p => p.matched_reference === filterRef);
      }

      if (filterStore !== 'all') {
        filtered = filtered.filter(p => p.site_name === filterStore);
      }

      if (pricedOnly || minPriceVal !== null || maxPriceVal !== null) {
        filtered = filtered.filter(p => {
          const num = extractNumericPrice(p.price);
          if (num === null || num <= 0) return false;
          if (minPriceVal !== null && !isNaN(minPriceVal) && num < minPriceVal) return false;
          if (maxPriceVal !== null && !isNaN(maxPriceVal) && num > maxPriceVal) return false;
          return true;
        });
      }

      if (boxPapersOnly) {
        filtered = filtered.filter(p => BOX_PAPERS_REGEX.test(p.title || ''));
      }

      if (deduplicate) {
        const seenUrls = new Set();
        const seenKeys = new Set();
        filtered = filtered.filter(p => {
          const normUrl = (p.url || '').split('?')[0].toLowerCase().replace(/\/+$/, '');
          const normTitle = (p.title || '').toLowerCase().replace(/\s+/g, ' ').trim();
          const normKey = `${(p.site_name || '').toLowerCase()}::${normTitle}::${extractNumericPrice(p.price) || ''}`;
          if ((normUrl && seenUrls.has(normUrl)) || seenKeys.has(normKey)) {
            return false;
          }
          if (normUrl) seenUrls.add(normUrl);
          seenKeys.add(normKey);
          return true;
        });
      }

      const dir = activeSortDir === 'asc' ? 1 : -1;
      if (activeSortField === 'price') {
        filtered.sort((a, b) => {
          const pa = extractNumericPrice(a.price);
          const pb = extractNumericPrice(b.price);
          if (pa === null && pb === null) return 0;
          if (pa === null) return 1;  // Always keep "Inquire" at bottom
          if (pb === null) return -1;
          return (pa - pb) * dir;
        });
      } else if (activeSortField === 'title') {
        filtered.sort((a, b) => (a.title || '').localeCompare(b.title || '', undefined, { sensitivity: 'base', numeric: true }) * dir);
      } else if (activeSortField === 'store') {
        filtered.sort((a, b) => (a.site_name || '').localeCompare(b.site_name || '', undefined, { sensitivity: 'base', numeric: true }) * dir);
      } else if (activeSortField === 'ref') {
        filtered.sort((a, b) => (a.matched_reference || '').localeCompare(b.matched_reference || '', undefined, { sensitivity: 'base', numeric: true }) * dir);
      } else {
        filtered.sort((a, b) => ((a.score || 0) - (b.score || 0)) * dir);
      }

      const hasExtraFilter = filterRef !== 'all' || filterStore !== 'all' || pricedOnly || boxPapersOnly || minPriceVal !== null || maxPriceVal !== null;
      if (btnResetResultFilters) {
        btnResetResultFilters.classList.toggle('hidden', !hasExtraFilter);
      }

      return filtered;
    }

    function exportCurrentResultsToCsv() {
      const rows = getFilteredAndSortedResults();
      if (rows.length === 0) {
        showToast('No search results to export yet. Run a search first.', 'warning');
        return;
      }

      const escapeCsv = (val) => {
        const str = String(val ?? '').replace(/\r?\n/g, ' ');
        return /[",]/.test(str) ? `"${str.replace(/"/g, '""')}"` : str;
      };

      const headers = ['Reference', 'Dealer', 'Product Title', 'Price', 'Match Score', 'Product URL', 'Dealer URL'];
      const csvLines = [headers.join(',')];
      rows.forEach(p => {
        csvLines.push([
          escapeCsv(p.matched_reference || searchInput.value.trim() || ''),
          escapeCsv(p.site_name || ''),
          escapeCsv(p.title || ''),
          escapeCsv(p.price || 'Inquire'),
          escapeCsv(p.score != null ? `${Math.round(p.score * 100)}%` : ''),
          escapeCsv(p.url || ''),
          escapeCsv(p.site_url || '')
        ].join(','));
      });

      const blob = new Blob(['\uFEFF' + csvLines.join('\r\n')], { type: 'text/csv;charset=utf-8;' });
      const blobUrl = URL.createObjectURL(blob);
      const safeQuery = (searchInput.value.trim() || 'watchlist')
        .replace(/[^a-zA-Z0-9._-]+/g, '_')
        .slice(0, 40);
      const dateStr = new Date().toISOString().slice(0, 10);

      const link = document.createElement('a');
      link.href = blobUrl;
      link.download = `watch_results_${safeQuery}_${dateStr}.csv`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
      showToast(`Exported ${rows.length} listing(s) to CSV.`, 'success');
    }

    function renderResults(activeQuery = '') {
      if (_snapshotTimer !== null) {
        clearTimeout(_snapshotTimer);
        _snapshotTimer = null;
      }
      resultsGrid.innerHTML = '';
      if (resultsTableBody) resultsTableBody.innerHTML = '';
      const filtered = getFilteredAndSortedResults();

      if (totalMatchesBadge) {
        totalMatchesBadge.textContent = filtered.length === currentResults.length
          ? `${filtered.length}`
          : `${filtered.length} / ${currentResults.length}`;
      }

      // Update Market Valuation Snapshot with active filtered listings
      updateMarketSnapshot(filtered, activeQuery);

      if (filtered.length === 0) {
        noMatchesState.classList.remove('hidden');
        if (marketSnapshotBar) marketSnapshotBar.classList.add('hidden');
        return;
      }

      noMatchesState.classList.add('hidden');

      // Render only the active view using a DocumentFragment (single DOM reflow)
      const frag = document.createDocumentFragment();
      if (currentViewMode === 'table' && resultsTableBody) {
        filtered.forEach(p => frag.appendChild(createTableRowElement(p)));
        resultsTableBody.appendChild(frag);
      } else {
        filtered.forEach(p => frag.appendChild(createCardElement(p)));
        resultsGrid.appendChild(frag);
      }
    }

    function setupEventListeners() {
      searchForm.addEventListener('submit', (e) => {
        e.preventDefault();
        executeSearch(searchInput.value.trim());
      });

      btnStopSearch.addEventListener('click', stopSearch);
      btnStatusStopSearch.addEventListener('click', stopSearch);
      btnSearchSelectedRefs.addEventListener('click', executeSelectedBatchSearch);

      // Select All / Deselect All References
      btnSelectAllRefs.addEventListener('click', () => {
        selectedReferences = new Set(currentReferences);
        updateReferencesUI();
      });

      btnDeselectAllRefs.addEventListener('click', () => {
        selectedReferences.clear();
        updateReferencesUI();
      });

      // Sync References from Google Doc
      btnSyncRefGdoc.addEventListener('click', async () => {
        try {
          btnSyncRefGdoc.innerHTML = '<i class="fa-solid fa-spinner animate-spin"></i> Syncing...';
          const res = await fetch('/api/references/sync-gdoc', { method: 'POST' });
          const data = await res.json();
          currentReferences = Array.isArray(data) ? data : (data.references || []);
          selectedReferences = new Set(currentReferences);
          updateReferencesUI();
          showToast(`Synced ${data.count} references from Google Doc!`, 'success');
        } catch (e) {
          showToast(`Failed to sync references: ${e.message}`, 'error');
        } finally {
          btnSyncRefGdoc.innerHTML = '<i class="fa-brands fa-google-drive text-emerald-400"></i><span>Sync Doc</span>';
        }
      });

      searchInput.addEventListener('input', () => {
        updateProtectedLaunchpad(searchInput.value);
        btnClearSearch.classList.toggle('hidden', !searchInput.value);
      });

      btnClearSearch.addEventListener('click', () => {
        searchInput.value = '';
        updateProtectedLaunchpad('');
        btnClearSearch.classList.add('hidden');
        searchInput.focus();
      });

      // References Editor UI Listeners
      btnInlineAddRef.addEventListener('click', async () => {
        const ref = inlineAddRefInput.value.trim();
        if (!ref) return;
        try {
          const res = await fetch('/api/references/add', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ reference: ref })
          });
          if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${res.status}`);
          }
          const data = await res.json();
          currentReferences = Array.isArray(data) ? data : (data.references || []);
          selectedReferences.add(ref);
          inlineAddRefInput.value = '';
          updateReferencesUI();
          showToast(`Added "${ref}" to watchlist.`, 'success');
        } catch (e) {
          showToast(`Failed to add reference: ${e.message}`, 'error');
        }
      });

      inlineAddRefInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          btnInlineAddRef.click();
        }
      });

      btnToggleRefEditor.addEventListener('click', () => {
        refEditorContainer.classList.toggle('hidden');
        if (!refEditorContainer.classList.contains('hidden')) {
          rawRefsTextarea.value = currentReferences.join('\n');
          rawRefsTextarea.focus();
          refEditorToggleText.textContent = 'Hide Editor';
        } else {
          refEditorToggleText.textContent = 'Edit Multi-List';
        }
      });

      btnCancelRefEditor.addEventListener('click', () => {
        refEditorContainer.classList.add('hidden');
        refEditorToggleText.textContent = 'Edit Multi-List';
      });

      btnSaveRefs.addEventListener('click', async () => {
        const raw_text = rawRefsTextarea.value;
        try {
          const res = await fetch('/api/references', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ raw_text })
          });
          if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${res.status}`);
          }
          const data = await res.json();
          currentReferences = Array.isArray(data) ? data : (data.references || []);
          selectedReferences = new Set([...selectedReferences].filter(r => currentReferences.includes(r)));
          updateReferencesUI();
          refEditorContainer.classList.add('hidden');
          refEditorToggleText.textContent = 'Edit Full List';
          showToast(`Saved ${currentReferences.length} watchlist reference(s).`, 'success');
        } catch (e) {
          showToast(`Failed to save references: ${e.message}`, 'error');
        }
      });

      btnResetRefsDefault.addEventListener('click', async () => {
        try {
          const res = await fetch('/api/references/sync-gdoc', { method: 'POST' });
          const data = await res.json();
          currentReferences = Array.isArray(data) ? data : (data.references || []);
          selectedReferences = new Set(); // None selected by default
          rawRefsTextarea.value = currentReferences.join('\n');
          updateReferencesUI();
          showToast(`Reloaded ${currentReferences.length} references from Google Doc.`, 'success');
        } catch (e) {
          showToast(`Failed to sync references: ${e.message}`, 'error');
        }
      });

      // Inline Quick Add Website
      btnInlineAdd.addEventListener('click', async () => {
        const url = inlineAddUrl.value.trim();
        if (!url) {
          showToast('Please enter a website URL.', 'warning');
          return;
        }
        try {
          const res = await fetch('/api/sites', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url })
          });
          if (res.ok) {
            inlineAddUrl.value = '';
            await fetchSites();
            showToast(`Added ${url} to searched websites.`, 'success');
          } else {
            const err = await res.json();
            showToast(`Error: ${err.detail || 'Could not add site'}`, 'error');
          }
        } catch (e) {
          showToast(`Error: ${e.message}`, 'error');
        }
      });

      // Inline Full List Editor
      btnToggleEditor.addEventListener('click', async () => {
        inlineEditorContainer.classList.toggle('hidden');
        if (!inlineEditorContainer.classList.contains('hidden')) {
          try {
            const res = await fetch('/api/sites/raw', { credentials: 'same-origin' });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            rawSitesTextarea.value = data.raw_text || '';
            rawSitesTextarea.focus();
          } catch (e) {
            showToast(`Failed to load websites list: ${e.message}`, 'error');
          }
        }
      });

      btnCancelEditor.addEventListener('click', () => {
        inlineEditorContainer.classList.add('hidden');
      });

      btnSaveRawSites.addEventListener('click', async () => {
        const raw_text = rawSitesTextarea.value;
        try {
          const res = await fetch('/api/sites/raw', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ raw_text })
          });
          if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${res.status}`);
          }
          const data = await res.json();
          showToast(`Saved! Now searching across ${data.count} websites.`, 'success');
          inlineEditorContainer.classList.add('hidden');
          await fetchSites();
        } catch (e) {
          showToast(`Failed to save: ${e.message}`, 'error');
        }
      });

      // Reset Websites to Google Doc
      btnResetToGdoc.addEventListener('click', syncFromGoogleDoc);
      btnSyncGdoc.addEventListener('click', syncFromGoogleDoc);
      if (btnSyncSiteGdoc) btnSyncSiteGdoc.addEventListener('click', syncFromGoogleDoc);

      async function syncFromGoogleDoc() {
        if (!confirm('Sync websites list directly from Google Drive document?')) return;
        try {
          btnSyncGdoc.innerHTML = '<i class="fa-solid fa-spinner animate-spin"></i> Syncing...';
          const res = await fetch('/api/sites/sync-gdoc', { method: 'POST' });
          const data = await res.json();
          showToast(`Google Doc synced! Loaded ${data.count} websites.`, 'success');
          await fetchSites();
        } catch (e) {
          showToast(`Sync error: ${e.message}`, 'error');
        } finally {
          btnSyncGdoc.innerHTML = '<i class="fa-brands fa-google-drive text-emerald-400"></i><span class="hidden sm:inline">Sync Websites Doc</span>';
        }
      }

      // Quick Select / Deselect All Sites
      btnSelectAll.addEventListener('click', async () => {
        currentSites.forEach(s => { s.enabled = true; });
        updateSitesUI();
        updateProtectedLaunchpad('');
        try {
          await fetch('/api/sites/toggle-all', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ enabled: true })
          });
        } catch (e) {
          console.error('Failed to persist select-all:', e);
        }
      });

      btnDeselectAll.addEventListener('click', async () => {
        currentSites.forEach(s => { s.enabled = false; });
        updateSitesUI();
        updateProtectedLaunchpad('');
        try {
          await fetch('/api/sites/toggle-all', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ enabled: false })
          });
        } catch (e) {
          console.error('Failed to persist deselect-all:', e);
        }
      });

      siteFilterInput.addEventListener('input', renderQuickChips);
      if (refFilterInput) refFilterInput.addEventListener('input', updateReferencesUI);

      // Filters & Collector Quick Filters
      filterRefSelect.addEventListener('change', () => renderResults());
      filterStoreSelect.addEventListener('change', () => renderResults());
      sortSelect.addEventListener('change', () => {
        syncSortFromDropdown(sortSelect.value);
        updateTableSortIndicators();
        saveUiPrefs();
        renderResults();
      });

      // Clickable Results Table Column Headers
      document.querySelectorAll('#resultsTableContainer th[data-sort-field]').forEach(th => {
        th.addEventListener('click', () => {
          const field = th.getAttribute('data-sort-field');
          if (activeSortField === field) {
            activeSortDir = activeSortDir === 'asc' ? 'desc' : 'asc';
          } else {
            activeSortField = field;
            activeSortDir = field === 'score' ? 'desc' : 'asc';
          }
          syncDropdownFromSort();
          updateTableSortIndicators();
          saveUiPrefs();
          renderResults();
        });
      });

      if (filterPricedOnly) {
        filterPricedOnly.addEventListener('change', () => {
          saveUiPrefs();
          renderResults();
        });
      }
      if (filterBoxPapers) {
        filterBoxPapers.addEventListener('change', () => {
          saveUiPrefs();
          renderResults();
        });
      }
      if (filterDeduplicate) {
        filterDeduplicate.addEventListener('change', () => {
          saveUiPrefs();
          renderResults();
        });
      }
      if (filterMinPrice) filterMinPrice.addEventListener('input', () => renderResults());
      if (filterMaxPrice) filterMaxPrice.addEventListener('input', () => renderResults());

      if (btnResetResultFilters) {
        btnResetResultFilters.addEventListener('click', () => {
          if (filterRefSelect) filterRefSelect.value = 'all';
          if (filterStoreSelect) filterStoreSelect.value = 'all';
          if (filterPricedOnly) filterPricedOnly.checked = false;
          if (filterBoxPapers) filterBoxPapers.checked = false;
          if (filterMinPrice) filterMinPrice.value = '';
          if (filterMaxPrice) filterMaxPrice.value = '';
          saveUiPrefs();
          renderResults();
          showToast('Filters reset.', 'info');
        });
      }

      if (btnClearHistory) {
        btnClearHistory.addEventListener('click', () => {
          try { localStorage.removeItem(RECENT_SEARCHES_KEY); } catch {}
          renderRecentSearches();
          showToast('Recent search history cleared.', 'info');
        });
      }

      // Export CSV (Client-Side from current filtered/sorted results)
      btnExportCsv.addEventListener('click', exportCurrentResultsToCsv);

      // Modal Open/Close (with scroll lock, backdrop click, and Escape key)
      const openSitesModal = () => {
        sitesModal.classList.remove('hidden');
        document.body.classList.add('overflow-hidden');
        renderSitesTable();
      };
      const closeSitesModal = () => {
        sitesModal.classList.add('hidden');
        document.body.classList.remove('overflow-hidden');
      };

      btnOpenSitesModal.addEventListener('click', openSitesModal);
      btnCloseSitesModal.addEventListener('click', closeSitesModal);
      btnCloseModalFooter.addEventListener('click', closeSitesModal);
      sitesModal.addEventListener('click', (e) => {
        if (e.target === sitesModal) closeSitesModal();
      });
      document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && !sitesModal.classList.contains('hidden')) {
          closeSitesModal();
        }
      });

      const modalSiteFilterInput = document.getElementById('modalSiteFilterInput');
      if (modalSiteFilterInput) {
        modalSiteFilterInput.addEventListener('input', renderSitesTable);
      }

      tabBtnList.addEventListener('click', () => switchTab('list'));
      tabBtnAdd.addEventListener('click', () => switchTab('add'));
      tabBtnBulk.addEventListener('click', () => switchTab('bulk'));

      // Add Site Form
      addSiteForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const payload = {
          url: document.getElementById('addSiteUrl').value.trim(),
          name: document.getElementById('addSiteName').value.trim(),
          category: document.getElementById('addSiteCategory').value.trim(),
          platform: document.getElementById('addSitePlatform').value,
        };

        try {
          const res = await fetch('/api/sites', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
          });
          if (res.ok) {
            showToast('Website added successfully!', 'success');
            addSiteForm.reset();
            await fetchSites();
            switchTab('list');
          } else {
            const err = await res.json();
            showToast(`Error: ${err.detail || 'Could not add website'}`, 'error');
          }
        } catch (err) {
          showToast(`Error: ${err.message}`, 'error');
        }
      });

      // Bulk Import Sites
      btnRunBulkImport.addEventListener('click', async () => {
        const text = bulkImportTextarea.value.trim();
        if (!text) {
          showToast('Please paste some website URLs first.', 'warning');
          return;
        }

        try {
          const res = await fetch('/api/sites/bulk', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ text, category: 'Dealer' })
          });
          if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${res.status}`);
          }
          const data = await res.json();
          const importedCount = data.added_count ?? data.count ?? 0;
          showToast(`Successfully imported ${importedCount} new website(s)!`, 'success');
          bulkImportTextarea.value = '';
          await fetchSites();
          switchTab('list');
        } catch (err) {
          showToast(`Failed to import: ${err.message}`, 'error');
        }
      });
    }

    function switchTab(tab) {
      tabBtnList.className = tab === 'list' ? 'py-3 text-amber-400 border-b-2 border-amber-400 flex items-center gap-2' : 'py-3 text-slate-400 hover:text-slate-200 border-b-2 border-transparent flex items-center gap-2';
      tabBtnAdd.className = tab === 'add' ? 'py-3 text-amber-400 border-b-2 border-amber-400 flex items-center gap-2' : 'py-3 text-slate-400 hover:text-slate-200 border-b-2 border-transparent flex items-center gap-2';
      tabBtnBulk.className = tab === 'bulk' ? 'py-3 text-amber-400 border-b-2 border-amber-400 flex items-center gap-2' : 'py-3 text-slate-400 hover:text-slate-200 border-b-2 border-transparent flex items-center gap-2';

      tabContentList.classList.toggle('hidden', tab !== 'list');
      tabContentAdd.classList.toggle('hidden', tab !== 'add');
      tabContentBulk.classList.toggle('hidden', tab !== 'bulk');
    }

    window.addEventListener('DOMContentLoaded', init);