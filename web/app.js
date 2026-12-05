/**
 * Log View Web — Interactive Promotional App & Simulator
 */

document.addEventListener('DOMContentLoaded', () => {
  // ==========================================
  // 1. Live Log Tail Simulator
  // ==========================================
  const logTableBody = document.getElementById('demo-log-body');
  const logCanvas = document.getElementById('log-canvas-container');
  const toggleTailBtn = document.getElementById('toggle-tail-btn');
  const tailStatusDot = document.getElementById('tail-status-dot');
  const tailStatusText = document.getElementById('tail-status-text');
  const clearLogBtn = document.getElementById('clear-log-btn');
  const addErrorBtn = document.getElementById('add-error-btn');
  const searchInput = document.getElementById('demo-search-input');
  const bufferCountEl = document.getElementById('buffer-count');
  const matchCountEl = document.getElementById('match-count');
  const levelChips = document.querySelectorAll('.level-chip');

  let isTailing = true;
  let activeLevel = 'ALL';
  let searchQuery = '';
  let logEntries = [];
  let timerId = null;

  const sampleLoggers = [
    'org.apache.catalina.core.ContainerBase',
    'com.example.service.OrderProcessor',
    'com.example.auth.OidcAuthenticator',
    'org.hibernate.SQL',
    'com.example.worker.DataSynchronizer',
    'io.undertow.request.io',
    'com.example.payment.StripeGateway'
  ];

  const sampleThreads = ['http-nio-8080-exec-1', 'http-nio-8080-exec-4', 'worker-pool-2', 'scheduled-sync-1', 'main'];

  const sampleMessages = {
    INFO: [
      'HTTP POST /api/v2/orders status=201 latency=42ms clientIp=192.168.1.105',
      'User session authenticated via Entra ID (OIDC) subject="usr_948a27b1"',
      'WebSocket connection established from client id="ws_session_8812"',
      'Scheduled task synchronization completed. Synchronized 142 records in 88ms',
      'HikariPool-1 - Connection pool status: active=3, idle=12, total=15'
    ],
    DEBUG: [
      'SELECT id, customer_id, total_amount, status FROM orders WHERE status = ? LIMIT 50',
      'Parsed JWT bearer token header: {alg: "RS256", typ: "JWT"}',
      'Cache lookup hit for key="user_profile:usr_948a27b1"',
      'Flushed 14 events to background queue'
    ],
    WARN: [
      'Slow database query detected: execution time 852ms (threshold: 500ms)',
      'Connection pool HikariPool-1 usage exceeded 80% (16/20 connections active)',
      'Token expiration nearing: token will expire in 120 seconds',
      'Rate limit approaching threshold for IP=10.0.4.22 (95/100 requests)'
    ]
  };

  function getFormattedTimestamp() {
    const now = new Date();
    const iso = now.toISOString();
    return iso.replace('Z', '').replace('.', ',');
  }

  function createLogEntry(level, logger, thread, message, stackTrace = null) {
    return {
      id: Date.now() + Math.random(),
      timestamp: getFormattedTimestamp(),
      level,
      thread: thread || sampleThreads[Math.floor(Math.random() * sampleThreads.length)],
      logger: logger || sampleLoggers[Math.floor(Math.random() * sampleLoggers.length)],
      message,
      stackTrace
    };
  }

  function renderLogRow(entry) {
    const tr = document.createElement('tr');
    tr.className = `log-row ${entry.level === 'ERROR' ? 'row-error' : entry.level === 'WARN' ? 'row-warn' : ''}`;
    tr.dataset.id = entry.id;
    tr.dataset.level = entry.level;

    const badgeClass = entry.level === 'ERROR' ? 'badge-error' :
                       entry.level === 'WARN' ? 'badge-warn' :
                       entry.level === 'INFO' ? 'badge-info' : 'badge-debug';

    let stackHtml = '';
    if (entry.stackTrace) {
      stackHtml = `<div class="log-stack">${escapeHtml(entry.stackTrace)}</div>`;
    }

    tr.innerHTML = `
      <td class="log-ts">${entry.timestamp}</td>
      <td><span class="log-badge ${badgeClass}">${entry.level}</span></td>
      <td class="log-thread">[${entry.thread}]</td>
      <td class="log-logger">${entry.logger}</td>
      <td class="log-msg">${escapeHtml(entry.message)}${stackHtml}</td>
    `;

    return tr;
  }

  function escapeHtml(str) {
    if (!str) return '';
    return str
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  function matchesFilter(entry) {
    if (activeLevel !== 'ALL' && entry.level !== activeLevel) {
      return false;
    }
    if (searchQuery.trim() !== '') {
      const q = searchQuery.toLowerCase();
      const combined = `${entry.timestamp} ${entry.level} ${entry.thread} ${entry.logger} ${entry.message} ${entry.stackTrace || ''}`.toLowerCase();
      try {
        const regex = new RegExp(searchQuery, 'i');
        if (!regex.test(combined)) return false;
      } catch (e) {
        if (!combined.includes(q)) return false;
      }
    }
    return true;
  }

  function updateView() {
    logTableBody.innerHTML = '';
    let matchCount = 0;

    logEntries.forEach(entry => {
      if (matchesFilter(entry)) {
        matchCount++;
        logTableBody.appendChild(renderLogRow(entry));
      }
    });

    bufferCountEl.textContent = logEntries.length;
    matchCountEl.textContent = matchCount;

    if (isTailing) {
      logCanvas.scrollTop = logCanvas.scrollHeight;
    }
  }

  function addLog(entry) {
    logEntries.push(entry);
    if (logEntries.length > 200) {
      logEntries.shift();
    }

    if (matchesFilter(entry)) {
      const row = renderLogRow(entry);
      logTableBody.appendChild(row);
      if (isTailing) {
        logCanvas.scrollTop = logCanvas.scrollHeight;
      }
    }

    bufferCountEl.textContent = logEntries.length;
    let currentMatches = logTableBody.children.length;
    matchCountEl.textContent = currentMatches;
  }

  function generateRandomLog() {
    const rand = Math.random();
    let level = 'INFO';
    if (rand < 0.55) level = 'INFO';
    else if (rand < 0.80) level = 'DEBUG';
    else if (rand < 0.95) level = 'WARN';
    else level = 'ERROR';

    if (level === 'ERROR') {
      injectError();
    } else {
      const msgs = sampleMessages[level];
      const msg = msgs[Math.floor(Math.random() * msgs.length)];
      addLog(createLogEntry(level, null, null, msg));
    }
  }

  function injectError() {
    const stack = `java.sql.SQLTransientConnectionException: HikariPool-1 - Connection is not available, request timed out after 30005ms.
    at com.zaxxer.hikari.pool.HikariPool.createTimeoutException(HikariPool.java:696)
    at com.zaxxer.hikari.pool.HikariPool.getConnection(HikariPool.java:197)
    at com.example.service.OrderProcessor.processPayment(OrderProcessor.java:142)
    at com.example.worker.DataSynchronizer.run(DataSynchronizer.java:89)
    at java.base/java.lang.Thread.run(Thread.java:1583)`;

    const entry = createLogEntry(
      'ERROR',
      'com.example.service.OrderProcessor',
      'http-nio-8080-exec-3',
      'Transaction failed while committing order orderId="ord_849202": Database connection timeout',
      stack
    );
    addLog(entry);
  }

  function startSimulator() {
    if (timerId) clearInterval(timerId);
    timerId = setInterval(() => {
      if (isTailing) {
        generateRandomLog();
      }
    }, 1400);
  }

  // Initial Seed
  for (let i = 0; i < 8; i++) {
    generateRandomLog();
  }
  startSimulator();

  // Control handlers
  toggleTailBtn.addEventListener('click', () => {
    isTailing = !isTailing;
    if (isTailing) {
      toggleTailBtn.classList.add('active');
      tailStatusText.textContent = 'ON';
      logCanvas.scrollTop = logCanvas.scrollHeight;
    } else {
      toggleTailBtn.classList.remove('active');
      tailStatusText.textContent = 'OFF';
    }
  });

  clearLogBtn.addEventListener('click', () => {
    logEntries = [];
    updateView();
  });

  addErrorBtn.addEventListener('click', () => {
    injectError();
  });

  // Filter chips
  levelChips.forEach(chip => {
    chip.addEventListener('click', () => {
      levelChips.forEach(c => c.classList.remove('active'));
      chip.classList.add('active');
      activeLevel = chip.dataset.level;
      updateView();
    });
  });

  // Search input
  let searchTimeout = null;
  searchInput.addEventListener('input', (e) => {
    clearTimeout(searchTimeout);
    searchTimeout = setTimeout(() => {
      searchQuery = e.target.value;
      updateView();
    }, 100);
  });

  // ==========================================
  // 2. Code Tabs Switcher
  // ==========================================
  const codeTabs = document.querySelectorAll('.code-tab');
  const tabContents = document.querySelectorAll('.tab-content');

  codeTabs.forEach(tab => {
    tab.addEventListener('click', () => {
      codeTabs.forEach(t => t.classList.remove('active'));
      tabContents.forEach(tc => tc.classList.remove('active'));

      tab.classList.add('active');
      const targetId = tab.dataset.tab;
      const targetContent = document.getElementById(targetId);
      if (targetContent) {
        targetContent.classList.add('active');
      }
    });
  });

  // ==========================================
  // 3. Copy to Clipboard Buttons
  // ==========================================
  const copyBtns = document.querySelectorAll('.copy-btn');
  copyBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      const targetId = btn.dataset.target;
      const targetEl = document.getElementById(targetId);
      if (targetEl) {
        const textToCopy = targetEl.innerText;
        navigator.clipboard.writeText(textToCopy).then(() => {
          const originalText = btn.textContent;
          btn.textContent = 'Copied!';
          btn.style.borderColor = 'var(--accent-primary)';
          btn.style.color = 'var(--accent-primary)';
          setTimeout(() => {
            btn.textContent = originalText;
            btn.style.borderColor = '';
            btn.style.color = '';
          }, 2000);
        });
      }
    });
  });

  // ==========================================
  // 4. FAQ Accordion
  // ==========================================
  const faqItems = document.querySelectorAll('.faq-item');
  faqItems.forEach(item => {
    const questionBtn = item.querySelector('.faq-question');
    questionBtn.addEventListener('click', () => {
      const isOpen = item.classList.contains('open');
      faqItems.forEach(otherItem => otherItem.classList.remove('open'));
      if (!isOpen) {
        item.classList.add('open');
      }
    });
  });
});
