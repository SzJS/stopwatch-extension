let startTime, timer, elapsed = 0;
let running = false;
let mode = 'normal'; // 'normal', 'pomodoro', 'break'
let notified = false;

let pomodoroMinutes = 25;
let breakMinutes = 5;

let history = [];
let sessionStartTime = null;

// Keep notified state in sync with background script
browser.storage.onChanged.addListener((changes, area) => {
  if (area === 'local' && changes.notified) {
    notified = changes.notified.newValue;
  }
});

// Load saved state on startup
browser.storage.local.get(['elapsed', 'running', 'startTime', 'mode', 'notified', 'pomodoroMinutes', 'breakMinutes', 'history', 'sessionStartTime']).then(result => {
  if (result.elapsed) {
    elapsed = result.elapsed;
  }
  if (result.mode) {
    mode = result.mode;
  }
  if (result.notified) {
    notified = result.notified;
  }
  if (result.pomodoroMinutes) {
    pomodoroMinutes = result.pomodoroMinutes;
    document.getElementById('pomodoroTime').value = pomodoroMinutes;
  }
  if (result.breakMinutes) {
    breakMinutes = result.breakMinutes;
    document.getElementById('breakTime').value = breakMinutes;
  }
  if (result.history) {
    history = result.history;
  }
  if (result.sessionStartTime) {
    sessionStartTime = result.sessionStartTime;
  }
  if (result.running && result.startTime) {
    running = true;
    startTime = result.startTime;
    timer = setInterval(update, 100);
  }
  updateDisplay();
  renderHistory();
  updateModeButtons();
  updateStartButton();
});

function updateDisplay() {
  const t = running ? Date.now() - startTime + elapsed : elapsed;
  const timeStr = new Date(t).toISOString().substring(14, 19);
  document.getElementById('time').textContent = timeStr;
  browser.sidebarAction.setTitle({ title: timeStr });
}

function saveState() {
  browser.storage.local.set({
    elapsed: elapsed,
    running: running,
    startTime: startTime,
    mode: mode,
    notified: notified,
    history: history,
    sessionStartTime: sessionStartTime
  });
}

function addToHistory(sessionMode, duration, completed) {
  const entry = {
    mode: sessionMode,
    duration: duration,
    completed: completed,
    timestamp: Date.now()
  };
  history.unshift(entry);
  // Keep only last 3 entries
  if (history.length > 3) {
    history = history.slice(0, 3);
  }
  renderHistory();
}

function renderHistory() {
  const listEl = document.getElementById('historyList');
  let html = '';

  // Show current timer if running or has elapsed time
  const currentTime = running ? Date.now() - startTime + elapsed : elapsed;
  if (currentTime > 0 || running) {
    const mins = Math.floor(currentTime / 60000);
    const secs = Math.floor((currentTime % 60000) / 1000);
    const durationStr = String(mins).padStart(2, '0') + ':' + String(secs).padStart(2, '0');
    const statusText = running ? 'In progress' : 'Paused';
    html += `
      <div class="history-item current">
        <div><span class="history-mode">${mode}</span> - <span class="history-duration">${durationStr}</span> (current)</div>
        <div class="history-time">${statusText}</div>
      </div>
    `;
  }

  // Show only 3 most recent history entries
  const recentHistory = history.slice(0, 3);

  if (recentHistory.length === 0 && !running && elapsed === 0) {
    listEl.innerHTML = '<div class="history-empty">No history yet</div>';
    return;
  }

  html += recentHistory.map(entry => {
    const mins = Math.floor(entry.duration / 60000);
    const secs = Math.floor((entry.duration % 60000) / 1000);
    const durationStr = String(mins).padStart(2, '0') + ':' + String(secs).padStart(2, '0');
    const date = new Date(entry.timestamp);
    const timeStr = date.toLocaleDateString() + ' ' + date.toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'});
    const status = entry.completed ? '' : ' (stopped)';
    return `
      <div class="history-item">
        <div><span class="history-mode">${entry.mode}</span> - <span class="history-duration">${durationStr}</span>${status}</div>
        <div class="history-time">${timeStr}</div>
      </div>
    `;
  }).join('');

  listEl.innerHTML = html;
}


document.getElementById('startBtn').addEventListener('click', function() {
  if (running) {
    // Pause the timer
    clearInterval(timer);
    elapsed += Date.now() - startTime;
    // Save to history when stopping
    if (elapsed > 0) {
      const completed = (mode === 'pomodoro' && elapsed >= pomodoroMinutes * 60 * 1000) ||
                        (mode === 'break' && elapsed >= breakMinutes * 60 * 1000) ||
                        mode === 'normal';
      addToHistory(mode, elapsed, completed && notified || mode === 'normal');
    }
    running = false;
  } else {
    // Start the timer
    clearInterval(timer);
    startTime = Date.now();
    running = true;
    // Reset notification state and session start time when starting fresh
    if (elapsed === 0) {
      notified = false;
      sessionStartTime = Date.now();
    }
    timer = setInterval(update, 100);
  }
  updateStartButton();
  saveState();
});

document.getElementById('resetBtn').addEventListener('click', function() {
  clearInterval(timer);
  elapsed = 0;
  running = false;
  mode = 'normal';
  notified = false;
  document.getElementById('time').textContent = "00:00";
  browser.sidebarAction.setTitle({ title: "00:00" });
  updateModeButtons();
  updateStartButton();
  renderHistory();
  saveState();
});

function updateModeButtons() {
  const pomodoroBtn = document.getElementById('pomodoroBtn');
  const breakBtn = document.getElementById('breakBtn');

  pomodoroBtn.classList.toggle('active', mode === 'pomodoro');
  breakBtn.classList.toggle('active', mode === 'break');
}

function updateStartButton() {
  const startBtn = document.getElementById('startBtn');
  const playIcon = startBtn.querySelector('.play-icon');
  const pauseIcon = startBtn.querySelector('.pause-icon');

  if (running) {
    playIcon.classList.add('hidden');
    pauseIcon.classList.remove('hidden');
    startBtn.title = 'Pause Timer';
  } else {
    playIcon.classList.remove('hidden');
    pauseIcon.classList.add('hidden');
    startBtn.title = elapsed === 0 ? 'Start Timer' : 'Resume Timer';
  }
}

document.getElementById('pomodoroBtn').addEventListener('click', function() {
  // Toggle pomodoro mode on/off
  if (mode === 'pomodoro') {
    mode = 'normal';
  } else {
    mode = 'pomodoro';
  }
  notified = false;
  updateModeButtons();
  renderHistory();
  saveState();
});

document.getElementById('breakBtn').addEventListener('click', function() {
  // Toggle break mode on/off
  if (mode === 'break') {
    mode = 'normal';
  } else {
    mode = 'break';
  }
  notified = false;
  updateModeButtons();
  renderHistory();
  saveState();
});

let lastHistoryUpdate = 0;

function update() {
  const t = Date.now() - startTime + elapsed;
  const timeStr = new Date(t).toISOString().substring(14, 19);
  document.getElementById('time').textContent = timeStr;
  browser.sidebarAction.setTitle({ title: timeStr });

  // Update history display every second
  if (Date.now() - lastHistoryUpdate >= 1000) {
    renderHistory();
    lastHistoryUpdate = Date.now();
  }

  // Notifications are handled by background.js to work even when sidebar is closed
}

// Dropdown toggles - only one can be open at a time
document.getElementById('settingsHeader').addEventListener('click', function() {
  const settingsSection = document.getElementById('settingsSection');
  const historySection = document.getElementById('historySection');

  if (settingsSection.classList.contains('expanded')) {
    settingsSection.classList.remove('expanded');
  } else {
    historySection.classList.remove('expanded');
    settingsSection.classList.add('expanded');
  }
});

document.getElementById('historyHeader').addEventListener('click', function() {
  const settingsSection = document.getElementById('settingsSection');
  const historySection = document.getElementById('historySection');

  if (historySection.classList.contains('expanded')) {
    historySection.classList.remove('expanded');
  } else {
    settingsSection.classList.remove('expanded');
    historySection.classList.add('expanded');
  }
});

// Save settings on input change
document.getElementById('pomodoroTime').addEventListener('change', function() {
  pomodoroMinutes = parseInt(this.value) || 25;
  browser.storage.local.set({ pomodoroMinutes });
});

document.getElementById('breakTime').addEventListener('change', function() {
  breakMinutes = parseInt(this.value) || 5;
  browser.storage.local.set({ breakMinutes });
});

// Double-click to edit time
document.getElementById('time').addEventListener('dblclick', function() {
  // Pause timer first
  clearInterval(timer);
  if (running) {
    elapsed += Date.now() - startTime;
  }
  running = false;
  saveState();

  const timeDiv = document.getElementById('time');
  const currentTime = timeDiv.textContent;

  // Replace with input
  const input = document.createElement('input');
  input.type = 'text';
  input.id = 'timeInput';
  input.value = currentTime;
  input.maxLength = 5;

  // Only allow numbers and colon
  input.addEventListener('input', function(e) {
    this.value = this.value.replace(/[^0-9:]/g, '');
  });

  input.addEventListener('keydown', function(e) {
    if (e.key === 'Enter') {
      saveTimeEdit(this.value);
    } else if (e.key === 'Escape') {
      cancelTimeEdit(currentTime);
    }
  });

  input.addEventListener('blur', function() {
    saveTimeEdit(this.value);
  });

  timeDiv.textContent = '';
  timeDiv.appendChild(input);
  timeDiv.classList.add('editing');
  input.focus();
  input.select();
});

function saveTimeEdit(value) {
  const timeDiv = document.getElementById('time');
  const parts = value.split(':');
  let minutes = 0, seconds = 0;

  if (parts.length === 2) {
    minutes = parseInt(parts[0]) || 0;
    seconds = parseInt(parts[1]) || 0;
  } else if (parts.length === 1) {
    minutes = parseInt(parts[0]) || 0;
  }

  // Clamp seconds to 0-59
  if (seconds > 59) seconds = 59;

  elapsed = (minutes * 60 + seconds) * 1000;
  const timeStr = String(minutes).padStart(2, '0') + ':' + String(seconds).padStart(2, '0');

  // Reset notification if time is now below threshold
  const threshold = mode === 'pomodoro' ? pomodoroMinutes * 60 * 1000 :
                    mode === 'break' ? breakMinutes * 60 * 1000 : Infinity;
  if (elapsed < threshold) {
    notified = false;
  }

  timeDiv.classList.remove('editing');
  timeDiv.textContent = timeStr;
  browser.sidebarAction.setTitle({ title: timeStr });

  updateStartButton();
  saveState();
}

function cancelTimeEdit(originalTime) {
  const timeDiv = document.getElementById('time');
  timeDiv.classList.remove('editing');
  timeDiv.textContent = originalTime;
}

