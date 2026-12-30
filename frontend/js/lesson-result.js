/** 课后答题/错题上报与沙箱通关结算按需懒加载模块（仅进入课程发生答题/结算时动态 import，守住 1Mbps 首屏 160KB 预算）。 */

export function createLessonResultHandlers(ctx) {
  const {
    state, dom, clamp, isVoiceCallSuppressing, pollStageEvents,
    ensureGameFinishBridge, refreshUnlocked, updateHeader, applyOutfit,
    renderStageTaintBadge, toast, outfitName, loadProgress,
    touchCachedLessonRecord, loadDailyQuest, navigateToLesson,
    showWelcomeCompanion, openDailyQuestChest, recordUserAction,
    syncHomeToServer, scheduleSilentSync,
  } = ctx;

  function postWrongSignal(data) {
    if (!state.profile) return;
    const meta = state.currentLesson || {};
    const payload = {
      event: "stage.wrong",
      lesson_id: data.lesson_id || meta.id || "adhoc",
      consecutive_wrong: clamp(Math.round(Number(data.consecutive_wrong) || 0), 0, 99),
      selected: data.selected === undefined ? null : data.selected,
      expected: data.expected === undefined ? null : data.expected,
      client_id: state.bridge ? state.bridge.getClientId() : null,
      voice_active: isVoiceCallSuppressing(),
      snapshot: state.bridge ? state.bridge.buildSnapshot() : null,
      recent_actions: state.bridge ? state.bridge.recentActions.slice(-18) : null,
    };
    recordUserAction("stage_wrong", {
      target: "答错",
      lesson_id: payload.lesson_id,
      detail: `连错${payload.consecutive_wrong}`,
      consecutive_wrong: payload.consecutive_wrong,
    }, { syncBackend: false });
    state.api.post(`/api/profiles/${state.profile.id}/events`, payload).then((resp) => {
      if (!state.sseConnected && resp && Array.isArray(resp.event_ids) && resp.event_ids.length) pollStageEvents();
    }).catch((e) => {
      console.warn("[kids-island] stage.wrong report failed", e && e.message);
    });
  }

  function resolveCurrentGameName(explicitName = "") {
    const cleanExplicit = typeof explicitName === "string" ? explicitName.trim() : "";
    if (cleanExplicit) return cleanExplicit.slice(0, 60);
    const meta = state.currentLesson || {};
    if (meta.title && meta.title !== "AI 现场改题") return String(meta.title).slice(0, 60);
    const st = state.stage ? state.stage.getState() : {};
    if (st.caption) return String(st.caption).slice(0, 60);
    if (state.htmlSummary && state.htmlSummary.title) return String(state.htmlSummary.title).slice(0, 60);
    if (state.stage && state.stage.iframe) {
      const ftitle = (state.stage.iframe.getAttribute("title") || "").trim();
      if (ftitle && ftitle !== "互动小舞台" && ftitle !== "互动小游戏") return ftitle.slice(0, 60);
    }
    if (meta.title) return String(meta.title).slice(0, 60);
    return st.kind === "html" ? "AI 现场小游戏" : "互动小游戏";
  }

  async function handleSandboxGameMessage(ev, raw) {
    const srcWin = ev.source;
    const loaded = await ensureGameFinishBridge();
    if (!loaded || !state.gameFinish) return;
    if (!state.stage || !state.stage.isActiveFrame(srcWin)) {
      state.gameFinish.recordRejection("source_mismatch", `sourceNull=${srcWin == null}`);
      return;
    }
    await loaded.mod.dispatchSandboxGameMessage(raw, { state, resolveCurrentGameName, showPostClearPanel, recordUserAction });
  }

  function showPostClearPanel(nextChoices, dailyQuest, stars, starNotice = null) {
    const has = !!(nextChoices && Array.isArray(nextChoices.items) && nextChoices.items.length);
    state.postClearChoices = has ? nextChoices : null;
    if (state.gameFinish) state.gameFinish.setPostClearChoices(state.postClearChoices);
    if (!has && !(dailyQuest && dailyQuest.slot_completed)) return;
    import("./daily-quest-overlay.js").then((mod) => {
      mod.renderPostClearChoices(dom.questNextBanner, {
        nextChoices: nextChoices || null,
        dailyQuest: dailyQuest || null,
        stars,
        starNotice,
      }, {
        onSelectChoice: (it) => navigateToLesson({
          id: it.lesson_id, pack_id: it.pack_id, title: it.title, kind: it.kind_type || "template",
          domain: it.domain || "math",
          quest_slot: typeof it.quest_slot === "number" ? it.quest_slot : undefined,
          is_wrong_review: !!it.is_wrong_review,
        }),
        onGoHome: () => {
          recordUserAction("go_home", { target: "首页" });
          showWelcomeCompanion();
          if (syncHomeToServer) syncHomeToServer();
        },
        onOpenChest: () => openDailyQuestChest(),
        onDismiss: () => {
          state.postClearChoices = null;
          if (state.gameFinish) state.gameFinish.clearPostClearChoices();
          if (scheduleSilentSync) scheduleSilentSync("post_clear_dismissed");
        },
      });
    }).catch((err) => { console.warn("[kids-island] post-clear overlay failed", err && err.message); });
  }

  async function submitLessonResult(data) {
    if (!state.profile) return;
    const st = state.stage.getState();
    const token = st.token;
    if (state.resultInFlight || state.lastSubmittedToken === token) {
      if (state.gameFinish) state.gameFinish.dedupedCount += 1;
      console.info("[kids-island] lesson.result ignored (duplicate/in-flight)", { token, inFlight: state.resultInFlight, lastToken: state.lastSubmittedToken });
      return;
    }
    state.resultInFlight = true;
    state.lastSubmittedToken = token;
    const meta = state.currentLesson || {};
    const isRemix = data.template === "ai_remix_html" || String(data.lesson_id || "").startsWith("remix-") || (!meta.id && meta.template === "ai_remix_html");
    const isHtmlSandbox = isRemix || (st.kind === "html" && !meta.id);
    const gs = state.gameSession;
    const payload = {
      lesson_id: isRemix ? (meta.id || "ai-custom-html") : (meta.id || data.lesson_id || "adhoc-lesson"),
      pack_id: isRemix ? null : (meta.id ? (meta.pack_id || (state.catalog ? state.catalog.pack_id : (state.pack ? state.pack.pack_id : ""))) : ""),
      domain: isRemix ? (data.domain || "math") : (meta.domain || data.domain || "math"),
      template: isRemix ? (data.template || "ai_remix_html") : (meta.template || meta.kind || "template"),
      score: clamp(Math.round(Number(data.score) || 0), 0, 100),
      attempts: clamp(Math.round(Number(data.attempts) || 1), 0, 1000),
      wrong_count: clamp(Math.round(Number(data.wrong_count) || 0), 0, 1000),
      hints_used: clamp(Math.round(Number(data.hints_used) || 0), 0, 1000),
      duration_sec: clamp(Math.round(Number(data.duration_sec) || 1), 0, 10800),
      wrong_details: Array.isArray(data.wrong_details) ? data.wrong_details.slice(0, 50) : [],
      game_session_id: gs.sessionId || null,
      play_mode: gs.playMode || "normal",
      tainted_by_ai: !!(gs.taintedByAi || isHtmlSandbox),
      taint_reason: gs.taintReason || (isHtmlSandbox ? "ai_custom_game" : null),
      quest_slot: typeof meta.quest_slot === "number" ? meta.quest_slot : null,
      is_wrong_review: !!meta.is_wrong_review,
      client_id: state.bridge ? state.bridge.getClientId() : null,
      voice_active: isVoiceCallSuppressing(),
    };
    if (Array.isArray(data.learned_chars)) payload.learned_chars = data.learned_chars.slice(0, 64);
    recordUserAction("lesson_result", { target: meta.title || payload.lesson_id, lesson_id: payload.lesson_id, detail: `得分${payload.score}`, score: payload.score }, { syncSdk: false, syncBackend: false });
    try {
      const resp = await state.api.post(`/api/profiles/${state.profile.id}/lesson-result`, payload);
      const prevUnlocked = new Set(state.unlocked);
      const backendNew = (resp.new_outfits || []).map((o) => (typeof o === "string" ? o : o.id)).filter(Boolean);
      state.profile.stars = resp.total_stars;
      const owned = new Set(state.profile.unlocked_outfits || []);
      for (const id of backendNew) owned.add(id);
      state.profile.unlocked_outfits = Array.from(owned);
      if (resp.daily_limit != null) {
        state.starQuota = {
          daily_earned: Number(resp.daily_earned) || 0,
          daily_limit: Number(resp.daily_limit) || 15,
          ai_daily_earned: Number(resp.ai_daily_earned) || 0,
          ai_daily_limit: Number(resp.ai_daily_limit) || 8,
        };
      }
      refreshUnlocked();
      if (!state.selectedOutfit && state.unlocked.has("dino_hat")) state.selectedOutfit = "dino_hat";
      updateHeader();
      applyOutfit();
      const newlyVisible = backendNew.filter((id) => !prevUnlocked.has(id) && state.outfits.some((o) => o.id === id));
      let starNotice = null;
      let finishNote = typeof data.ending === "string" && data.ending ? `结局:${data.ending}` : "";
      if (resp.play_mode === "demo" || resp.decision_status === "skipped_demo_mode") {
        renderStageTaintBadge({ showRetry: true, customText: "波波示范完成啦 · 本局不计星" });
        toast("波波示范完成啦！点「轮到我来试试！」自己闯关赢星星吧", 2600);
        starNotice = { kind: "demo", text: "本局为波波示范模式，不计入星星；点「轮到我来试试！」自己闯关就能赢星星啦。" };
      } else if (resp.tainted_by_ai && Number(resp.stars_awarded || 0) === 0) {
        if (resp.decision_status === "default_zero_js_injected") {
          renderStageTaintBadge({
            showRetry: true,
            customText: "本局有 AI 画面/题目调整且未开启保分 · 暂未计星星（纯调画面可让波波保留星星）",
          });
          toast("本局未开启保分暂未计星，纯调画面可让波波保留星星", 3200);
          starNotice = {
            kind: "tainted_unkept",
            text: "本局因使用了 AI 画面/题目调整且未开启保分，暂未获得星星；若只是调整画面样式，可告诉波波帮你保留本局星星，或点「轮到我来试试！」独立通关赢星星。",
          };
          if (!finishNote) {
            finishNote = `JS注入暂未计星(sid=${resp.game_session_id || ""})纯样式请保分`;
          }
        } else {
          toast("小游戏完成啦！波波正在看看你的表现～", 1800);
        }
      } else {
        const keptJs = !!(resp.keep_score_applied || resp.decision_status === "awarded_js_keep_score");
        if (keptJs) {
          state.gameSession.keepScoreApplied = true;
          state.gameSession.keepScoreArmed = false;
          renderStageTaintBadge({
            showRetry: false,
            keepScored: true,
            customText: `波波已保留本局星星 · 获得 ${resp.stars_awarded} 颗星`,
          });
          starNotice = {
            kind: "keep_scored",
            text: `波波已为本局保留星星资格，独立通关获得 ${resp.stars_awarded} 颗星星！`,
          };
        } else if (!resp.tainted_by_ai && (state.gameSession.taintedByAi || state.gameSession.jsInjected)) {
          state.gameSession.taintedByAi = false;
          state.gameSession.jsInjected = false;
          state.gameSession.taintReason = "";
          state.gameSession.keepScoreArmed = false;
          state.gameSession.keepScoreApplied = false;
          renderStageTaintBadge({ showRetry: false });
        }
        state.rewards.celebrate({
          stars: resp.stars,
          starsAwarded: resp.stars_awarded,
          totalStars: resp.total_stars,
          newOutfits: newlyVisible,
          stageRect: dom.stageView.getBoundingClientRect(),
        });
        if (newlyVisible.length) {
          const names = newlyVisible.map((id) => outfitName(id)).join("、");
          toast(`解锁新配饰：${names}！去换装间看看吧`, 2600);
        } else if (keptJs) {
          toast(`太棒啦！本局星星已保留，获得 ${resp.stars_awarded} 颗星星`, 2400);
        } else if (resp.decision_status === "capped_daily") {
          toast("今天的星星罐子已经装满啦，继续开心玩吧！", 2400);
        } else if (resp.first_clear) {
          toast(`闯关成功！获得 ${resp.stars_awarded} 颗星星`, 1700);
        }
      }
      state.postClearChoices = (resp && resp.next_choices && Array.isArray(resp.next_choices.items) && resp.next_choices.items.length)
        ? resp.next_choices
        : null;
      if (!state.gameFinish) await ensureGameFinishBridge();
      if (state.gameFinish) {
        const totalCount = data.total_count ?? data.rounds ?? data.keywords_total ?? null;
        const correctCount = data.correct_count != null
          ? data.correct_count
          : Math.max(0, payload.attempts - payload.wrong_count);
        state.gameFinish.notifyFinish({
          sourceType: isHtmlSandbox ? "html_sandbox" : "builtin",
          gameName: resolveCurrentGameName(data.game_name || data.title || ""),
          lessonId: payload.lesson_id,
          template: payload.template,
          stageToken: token,
          runId: typeof data.run_id === "string" ? data.run_id : "",
          cleared: data.cleared !== false,
          reason: typeof data.reason === "string" ? data.reason : "cleared",
          score: payload.score,
          stars: resp.stars,
          totalStars: resp.total_stars,
          correctCount,
          totalCount,
          attempts: payload.attempts,
          wrongCount: payload.wrong_count,
          hintsUsed: payload.hints_used,
          durationSec: payload.duration_sec,
          note: finishNote,
          nextChoices: resp.next_choices || null,
        });
      }
      if (!state.sseConnected && resp && Array.isArray(resp.event_ids) && resp.event_ids.length) pollStageEvents();
      loadProgress();
      if (resp.play_mode !== "demo") {
        touchCachedLessonRecord(payload.pack_id, payload.lesson_id, {
          played: true,
          passed: (!resp.tainted_by_ai || !!resp.keep_score_applied) && Number(resp.stars || 0) >= 1,
          stars: (!resp.tainted_by_ai || !!resp.keep_score_applied) ? Number(resp.stars || 0) : 0,
          score: payload.score,
          isResult: true,
        });
      }
      if (resp && resp.daily_quest) loadDailyQuest().catch(() => {});
      showPostClearPanel(
        resp.next_choices || null,
        resp.daily_quest || null,
        resp.tainted_by_ai && Number(resp.stars_awarded || 0) === 0 ? null : (resp.keep_score_applied ? resp.stars_awarded : resp.stars),
        starNotice,
      );
      if (payload.pack_id === "hanzi-curriculum" || String(payload.lesson_id || "").startsWith("hanzi-")) {
        state.hanziIndex = null;
        state.hanziGradeCache.clear();
      }
    } catch (e) {
      console.error("[kids-island] lesson-result failed", e);
      state.lastSubmittedToken = null;
      toast("没记住这次成绩，我们再试一次吧", 2200);
    } finally {
      state.resultInFlight = false;
    }
  }

  return { postWrongSignal, resolveCurrentGameName, handleSandboxGameMessage, submitLessonResult };
}
