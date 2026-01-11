let timer;

function updateBadge() {
  browser.storage.local.get(['elapsed', 'running', 'startTime']).then(result => {
    let t = result.elapsed || 0;
    if (result.running && result.startTime) {
      t += Date.now() - result.startTime;
    }
    const mins = Math.floor(t / 60000);
    const badgeText = mins > 0 ? String(mins) : '';
    browser.browserAction.setBadgeText({ text: badgeText });
    browser.browserAction.setBadgeBackgroundColor({ color: '#1c1b22' });
  });
}

// Update badge every second
timer = setInterval(updateBadge, 1000);
updateBadge();

// Open sidebar when toolbar button is clicked
browser.browserAction.onClicked.addListener(() => {
  browser.sidebarAction.toggle();
});
