/** 按需懒加载的温和护眼提醒弹窗控制器与样式（冷启动首屏 0 字节开销，#986）。 */

const REST_LAYER_CSS = `
@keyframes restFadeIn{from{opacity:0}to{opacity:1}}
.rest-layer{position:fixed;inset:0;z-index:90;display:flex;align-items:center;justify-content:center;background:linear-gradient(180deg,#2c3e73 0%,#5c58a0 54%,#d6909d 100%);overflow:hidden;animation:restFadeIn .35s ease}
.rest-stars{position:absolute;inset:0;background-image:radial-gradient(2px 2px at 12% 18%,#fff 50%,transparent 51%),radial-gradient(1.5px 1.5px at 26% 10%,#fff 50%,transparent 51%),radial-gradient(2px 2px at 42% 22%,#ffe9a8 50%,transparent 51%),radial-gradient(1.5px 1.5px at 64% 12%,#fff 50%,transparent 51%),radial-gradient(2px 2px at 78% 24%,#fff 50%,transparent 51%),radial-gradient(1.5px 1.5px at 90% 10%,#ffe9a8 50%,transparent 51%),radial-gradient(1.5px 1.5px at 54% 8%,#fff 50%,transparent 51%),radial-gradient(2px 2px at 8% 36%,#fff 50%,transparent 51%),radial-gradient(1.5px 1.5px at 34% 32%,#fff 50%,transparent 51%);opacity:.85;animation:starTwinkle 4s ease-in-out infinite alternate}
@keyframes starTwinkle{from{opacity:.55}to{opacity:1}}
.rest-moon{position:absolute;top:9%;right:9%;width:110px;height:110px;border-radius:50%;background:radial-gradient(circle at 36% 34%,#fff9d9,#ffe27a);box-shadow:0 0 0 18px rgba(255,226,122,.16),0 0 60px 18px rgba(255,226,122,.35)}
.rest-card{position:relative;z-index:2;width:min(90vw,560px);max-height:calc(100% - 20px);display:flex;flex-direction:column;align-items:center;gap:8px;padding:20px 26px 24px;border-radius:36px;background:linear-gradient(180deg,rgba(255,253,246,.94),rgba(255,239,207,.94));box-shadow:0 16px 0 rgba(60,45,100,.35),0 26px 50px rgba(20,25,60,.35);text-align:center}
.rest-bobo{width:min(42vw,240px);height:min(34dvh,230px);aspect-ratio:240 / 260}
.rest-title{margin:0;font-size:clamp(28px,4vw,38px);color:#6b4428;font-weight:normal;letter-spacing:1px}
.rest-text{margin:0;font-size:clamp(17px,2.2vw,21px);line-height:1.5;color:#7a5a3a}
.rest-count{padding:6px 18px;border-radius:999px;background:#ffe1b3;color:#9a5a1d;font-size:18px}
.rest-btn{min-height:58px;padding:0 30px;border:0;border-radius:22px;background:linear-gradient(180deg,#ffe08a,#ffbe55);box-shadow:0 5px 0 #d49a31;color:#6b3b12;font-size:21px;cursor:pointer;margin-top:4px}
.rest-btn:disabled{background:#e8dfcf;color:#a89c8a;box-shadow:0 5px 0 #c9bfae;cursor:not-allowed}
.rest-btn:active:not(:disabled){transform:translateY(4px);box-shadow:0 1px 0 #d49a31}
.rest-actions{display:flex;flex-wrap:wrap;gap:12px;justify-content:center;margin-top:6px;width:100%}
.rest-btn-home{background:linear-gradient(180deg,#fffdf8,#f2e4cc);box-shadow:0 5px 0 #cbb591;color:#6b4428}
.rest-btn-home:active:not(:disabled){transform:translateY(4px);box-shadow:0 1px 0 #cbb591}
@media (max-height:700px){.rest-card{gap:5px;padding:12px 22px 16px}.rest-bobo{height:min(28dvh,190px)}}
`;

function ensureRestStyle() {
  if (typeof document === "undefined" || document.getElementById("eyecare-rest-style")) return;
  const st = document.createElement("style");
  st.id = "eyecare-rest-style";
  st.textContent = REST_LAYER_CSS;
  document.head.appendChild(st);
}

export function createEyecareRest({
  state,
  dom,
  BoboView,
  closeAllLayers,
  showWelcomeCompanion,
  updatePlaytimeState,
  markPlaytimeActivity,
  isVoiceCallSuppressing,
  toast,
}) {
  let bound = false;

  function bindOnce() {
    ensureRestStyle();
    if (bound) return;
    bound = true;
    if (dom.restContinue) dom.restContinue.addEventListener("click", () => continueAfterRest());
    if (dom.restGoHome) dom.restGoHome.addEventListener("click", () => closeRestScreen({ goHome: true }));
  }

  function openRestScreen(reason = "reached") {
    bindOnce();
    if (state.restOpen) return;
    if (reason !== "force" && state.profile && state.profile.eyecare_enabled === false) return;
    if (state.restShown && reason !== "force" && reason !== "continuous") return;
    state.restOpen = true;
    state.restShown = true;
    if (
      state.supaiSdk
      && state.supaiSdk.getState().status === "connected"
      && isVoiceCallSuppressing()
      && state.supaiSdk.notifyMajorEvent
    ) {
      state.supaiSdk.notifyMajorEvent({
        eventKind: "eyecare_reached",
        title: "护眼休息",
        suggestedSpeech: "已经玩了一会儿啦，让小眼睛休息一下，休息好可以继续玩哦！",
        allowSilence: true,
      }).catch(() => {});
    }
    closeAllLayers();
    dom.restLayer.hidden = false;
    if (!state.restBobo || state.restBobo.container !== dom.restBobo) {
      state.restBobo = new BoboView(dom.restBobo, { outfit: state.selectedOutfit, baseState: "sleepy" });
    } else {
      state.restBobo.setOutfit(state.selectedOutfit);
      state.restBobo.setState("sleepy");
    }
    state.restRemaining = 20;
    dom.restContinue.disabled = false;
    dom.restContinue.textContent = "继续玩一会儿 (+15分钟)";
    dom.restCountdown.textContent = `休息倒计时 ${state.restRemaining} 秒`;
    state.sfx.play("rest");
    if (state.restTimer) clearInterval(state.restTimer);
    state.restTimer = setInterval(() => {
      state.restRemaining -= 1;
      if (state.restRemaining <= 0) {
        clearInterval(state.restTimer);
        state.restTimer = null;
        dom.restCountdown.textContent = "休息好啦，慢慢睁开眼睛吧";
        dom.restContinue.textContent = "我休息好啦，继续玩";
      } else {
        dom.restCountdown.textContent = `休息倒计时 ${state.restRemaining} 秒`;
      }
    }, 1000);
  }

  async function continueAfterRest() {
    if (!state.restOpen) return;
    const needExtend = !!(state.profile && state.playtime && state.playtime.reached);
    closeRestScreen({ silent: true });
    state.restShown = false;
    state.playtimeSessionActiveSec = 0;
    markPlaytimeActivity();
    if (needExtend && !state.authExpired) {
      try {
        const ext = await state.api.post(`/api/profiles/${state.profile.id}/playtime/extend`, { minutes: 15 });
        if (ext) updatePlaytimeState(ext);
        toast("已为你续时 15 分钟，注意保持看屏幕的距离哦～", 2000);
        return;
      } catch (e) {
        console.warn("[kids-island] playtime extend failed", e && e.message);
      }
    }
    toast("欢迎回来，小眼睛休息好啦～", 1600);
  }

  function closeRestScreen({ silent = false, goHome = false } = {}) {
    if (!state.restOpen) return;
    state.restOpen = false;
    if (state.restTimer) {
      clearInterval(state.restTimer);
      state.restTimer = null;
    }
    dom.restLayer.hidden = true;
    state.restBobo = null;
    state.playAccum = 0;
    state.playtimeSessionActiveSec = 0;
    markPlaytimeActivity();
    const curStage = state.stage ? state.stage.getState() : null;
    if (goHome || (curStage && curStage.kind === "companion" && curStage.scene === "sleepy")) {
      showWelcomeCompanion();
    }
    state.sfx.play("tap");
    if (!silent) toast("欢迎回来，小眼睛休息好啦～", 1600);
  }

  bindOnce();
  return { openRestScreen, continueAfterRest, closeRestScreen };
}
