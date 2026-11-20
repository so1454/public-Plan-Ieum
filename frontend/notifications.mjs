// 알림 하나만 유지한다. 이전 타이머가 새 알림을 닫지 않도록 버전을 검사한다.
export function createNoticeController({show, hide, schedule = setTimeout, cancel = clearTimeout} = {}) {
  let timer = null, version = 0, current = null;
  function clearTimer() {if (timer !== null) cancel(timer);timer = null;}
  function dismiss() {clearTimer();version++;current = null;hide();}
  function resume() {
    clearTimer();if (!current) return;
    const token = ++version;
    timer = schedule(() => {if (token === version) dismiss();}, current.kind === 'error' ? 6000 : current.kind === 'warning' ? 5000 : 3500);
  }
  return {
    notify(message, kind = '') {
      clearTimer();version++;
      if (!message) {current = null;hide();return;}
      current = {message, kind};show(message, kind);resume();
    },
    dismiss, pause() {clearTimer();version++;}, resume,
  };
}
