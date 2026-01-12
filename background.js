let timer;

function sendNotification(title, message) {
  browser.notifications.create({
    type: 'basic',
    iconUrl: 'icon.svg',
    title: title,
    message: message
  });
}

function updateBadgeAndCheckNotifications() {
  browser.storage.local.get(['elapsed', 'running', 'startTime', 'mode', 'notified', 'pomodoroMinutes', 'breakMinutes']).then(result => {
    let t = result.elapsed || 0;
    if (result.running && result.startTime) {
      t += Date.now() - result.startTime;
    }
    const mins = Math.floor(t / 60000);
    const badgeText = mins > 0 ? String(mins) : '';
    browser.browserAction.setBadgeText({ text: badgeText });
    browser.browserAction.setBadgeBackgroundColor({ color: '#1c1b22' });

    // Check for notifications
    if (result.running && !result.notified) {
      const pomodoroMinutes = result.pomodoroMinutes || 25;
      const breakMinutes = result.breakMinutes || 5;

      if (result.mode === 'pomodoro' && t >= pomodoroMinutes * 60 * 1000) {
        sendNotification('Pomodoro Complete!', 'Time for a break!');
        browser.storage.local.set({ notified: true });
      } else if (result.mode === 'break' && t >= breakMinutes * 60 * 1000) {
        sendNotification('Break Over!', 'Time to get back to work!');
        browser.storage.local.set({ notified: true });
      }
    }
  });
}

// Update badge and check notifications every second
timer = setInterval(updateBadgeAndCheckNotifications, 1000);
updateBadgeAndCheckNotifications();

// Open sidebar when toolbar button is clicked
browser.browserAction.onClicked.addListener(() => {
  browser.sidebarAction.toggle();
});
