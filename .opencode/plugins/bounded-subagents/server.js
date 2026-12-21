// OpenCode 2.5 local server hook. No tools, network calls or permission overrides are added.
export const SUBAGENT_TIMEOUT_MS = 240000;
export function createPlugin(timeoutMs = SUBAGENT_TIMEOUT_MS) {
  if (!Number.isSafeInteger(timeoutMs) || timeoutMs <= 0 || timeoutMs > 2147479647)
    throw new RangeError("Ожидание специалиста должно быть положительным конечным интервалом.");
  return {
    id: "mas.bounded-subagents",
    async setup(ctx) {
      const active = new Map();
      const analysed = new Set();
      const attempts = new Map();
      const roles = new Set(["coordinator", "analyst", "designer", "reviewer"]);
      const allowedTools = new Set(["read", "skill", "subagent"]);
      await ctx.session.hook("prompt", event => {
        if (!active.has(event.sessionID)) {analysed.delete(event.sessionID); attempts.delete(event.sessionID);}
      });
      await ctx.tool.hook("execute.before", async event => {
        if (roles.has(event.agent) && !allowedTools.has(event.tool))
          throw new Error("Инструмент не разрешён в рабочей МАС.");
        if (event.tool !== "subagent") return;
        if (event.agent !== "coordinator" || !["analyst", "designer", "reviewer"].includes(event.input?.agent))
          throw new Error("Вызов специалиста не разрешён для этой роли или адресата; статус partial.");
        const previous = active.get(event.sessionID);
        if (previous) {
          if (previous.expired || Date.now() > previous.deadline)
            throw new Error("Предыдущий вызов не завершился в срок; начните новую сессию, статус partial.");
          if (previous.agent === event.input?.agent || event.input?.sessionID)
            throw new Error("Этот специалист уже выполняется; повторный вызов отклонён, статус partial.");
          let queueTimer;
          try {
            const ready = await Promise.race([previous.done.then(() => true), new Promise(resolve => {queueTimer = setTimeout(() => resolve(false), timeoutMs + 4000);})]);
            if (!ready) {
              previous.expired = true;
              throw new Error("Очередь специалистов недоступна или превышено ожидание; статус partial.");
            }
            if (active.has(event.sessionID))
              throw new Error("Очередь занята другим вызовом; статус partial.");
          } finally {clearTimeout(queueTimer);}
        }
        if (event.input?.agent === "designer" && !analysed.has(event.sessionID))
          throw new Error("Проектирование заблокировано: сначала требуется успешный анализ; статус partial.");
        const role = event.input?.agent;
        const roleCounts = attempts.get(event.sessionID) || new Map();
        const limit = role === "analyst" ? 1 : 2;
        if ((roleCounts.get(role) || 0) >= limit)
          throw new Error("Достигнут предел вызовов специалиста в этом запросе; статус partial.");
        roleCounts.set(role, (roleCounts.get(role) || 0) + 1);
        attempts.set(event.sessionID, roleCounts);
        let release;
        const done = new Promise(resolve => {release = resolve;});
        active.set(event.sessionID, {id:event.id, agent:event.input?.agent, done, release, deadline:Date.now()+timeoutMs+4000, expired:false});
      });
      await ctx.tool.hook("execute.after", async event => {
        if (event.tool !== "subagent" || active.get(event.sessionID)?.id !== event.id) return;
        let timer, childId, keepBlocked = false;
        try {
          if (event.status !== "completed") {
            // An error is not proof that no child was started.
            keepBlocked = true;
            return;
          }
          childId = event.result?.metadata?.sessionID;
          if (!childId) {
            keepBlocked = true;
            throw new Error("Неизвестно, запущен ли субагент: отсутствует идентификатор. Начните новую сессию; статус partial.");
          }
          const readResult = async () => {
            await ctx.session.wait({sessionID: childId});
            const session = await ctx.session.get({sessionID: childId});
            if (session.outcome !== "succeeded") throw new Error("Субагент завершился без успешного результата; статус partial.");
            const messages = await ctx.session.context({sessionID: childId});
            const text = messages.filter(m => m.type === "assistant").flatMap(m => m.content || []).filter(c => c.type === "text").map(c => c.text).join("\n").trim();
            if (!text) throw new Error("Субагент завершился без текстового результата; статус partial.");
            return text;
          };
          const result = await Promise.race([
            readResult().then(text => ({text})),
            new Promise(resolve => {timer = setTimeout(() => resolve({timeout:true}), timeoutMs);})
          ]);
          if (result.timeout) throw new Error("Превышено время ожидания субагента; запрошено прерывание, статус partial.");
          if (event.input?.agent === "analyst") {
            // Fail closed: an idle/succeeded session can still report partial or blocked.
            const status = result.text.match(/^\s*(?:[-*]\s*)?(?:\*\*)?`?status`?(?:\*\*)?\s*:\s*(?:\*\*)?\s*`?(complete|needs_clarification|partial|blocked)\b/im)?.[1]?.toLowerCase();
            if (status === "complete" || status === "needs_clarification") analysed.add(event.sessionID);
          }
          event.result = {...event.result, output:{sessionID:childId,status:"completed",output:result.text}, content:[{type:"text",text:"Фактический результат субагента ("+childId+"):\n"+result.text}], metadata:{...event.result.metadata,status:"completed"}};
        } catch (error) {
          if (childId) {
            // Fail closed: an interrupted child may still be running; do not launch another in this session.
            keepBlocked = true;
            await Promise.race([ctx.session.interrupt({sessionID:childId,resume:false}).catch(() => undefined), new Promise(resolve => setTimeout(resolve,3000))]);
          }
          throw error;
        } finally {
          clearTimeout(timer);
          const lease = active.get(event.sessionID);
          if (lease?.id === event.id) {
            if (keepBlocked) lease.expired = true;
            else active.delete(event.sessionID);
            lease.release();
          }
        }
      });
    }
  };
}
export default createPlugin();
