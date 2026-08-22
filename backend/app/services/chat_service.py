# app/services/chat_service.py
# 统一对话链路：工具调用(地图/仿真) + 法规 RAG 检索 + 闲聊，三合一
#
# 设计说明：
#   - RAG 检索本身注册为一个工具 (search_regulations)，由 LLM 统一路由意图。
#     这是 Agentic RAG 的标准形态，也为后续 MCP 动态挂载外部工具铺路。
#   - 语义缓存 / 指标计数走 app.services.local_cache（SQLite 持久化，无 Redis）。
#   - 对话历史唯一来源为数据库 ChatMessage 表（去掉了原 Redis 双轨存储）。
import asyncio
import json
import logging
import re

from langchain_core.messages import HumanMessage, ToolMessage, AIMessage, SystemMessage
from langchain_core.tools import tool

from app.core.constants import ChatConstants
from app.core.prompts import AGENT_SYSTEM_PROMPT, RAG_SYSTEM_PROMPT
from app.models.chat import ChatMessage
from app.services.ai_providers import build_chat_llm
from app.services.local_cache import SemanticCache, Metrics
from app.services.retrieval_service import RetrievalService
from app.services.tool_service import (
    agent_get_route,
    agent_search_nearby,
    agent_congestion_check,
    agent_ev_charge_plan,
    agent_ev_charge_simulation
)

logger = logging.getLogger("ChatService")

RAG_TOOL_NAME = "search_regulations"


@tool
async def search_regulations(query: str):
    """当用户咨询交通法规、法律条文、违章处罚、扣分罚款、驾驶证申领规定、国标交通标志标线、
    事故责任认定、典型案例等知识性问题时，必须调用本工具检索法规知识库。
    query 必须是补全了主语、场景和上下文的完整独立问题（结合历史对话消解指代）。"""
    # 占位实现：该工具由 ChatService 拦截并执行完整 RAG 流程，不会真正走到这里
    return ""


MAP_TOOLS = [
    agent_get_route,
    agent_search_nearby,
    agent_congestion_check,
    agent_ev_charge_plan,
    agent_ev_charge_simulation
]


class ChatService:
    def __init__(self, db, current_user=None):
        self.db = db
        self.current_user = current_user

        # 主对话 LLM（温度稍高，用于路由与闲聊）与 RAG 生成 LLM（温度 0，严谨作答）
        self.llm = build_chat_llm(db, current_user, temperature=0.3, streaming=True)
        self.rag_llm = build_chat_llm(db, current_user, temperature=0, streaming=True)

        self.tools = MAP_TOOLS + [search_regulations]
        self.llm_with_tools = self.llm.bind_tools(self.tools)

        # 检索服务可缺席（未配置 Embedding 时闲聊和地图工具仍可用）
        try:
            self.retrieval = RetrievalService(db, current_user)
        except Exception as e:
            logger.warning(f"检索服务未启用: {e}")
            self.retrieval = None

    # ==========================================================
    # 历史对话
    # ==========================================================

    def _load_history(self, session_id, current_query):
        rows = self.db.query(ChatMessage).filter(
            ChatMessage.session_id == session_id
        ).order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()) \
            .limit(ChatConstants.MAX_HISTORY_MESSAGES + 1).all()
        rows = list(reversed(rows))

        # 接口层在调用前已把本轮用户提问写库，这里剔除避免重复
        if rows and rows[-1].role == "user" and (rows[-1].content or "").strip() == current_query.strip():
            rows = rows[:-1]
        rows = rows[-ChatConstants.MAX_HISTORY_MESSAGES:]

        messages, plain_lines = [], []
        for row in rows:
            content = row.content or ""
            if row.role == "user":
                messages.append(HumanMessage(content=content))
                plain_lines.append(f"用户: {content}")
            elif row.role == "ai":
                clean = re.sub(r"<[^>]+>", " ", content)
                messages.append(AIMessage(content=clean))
                plain_lines.append(f"助手: {clean}")
        return messages, "\n".join(plain_lines)

    # ==========================================================
    # 输出清洗
    # ==========================================================

    @staticmethod
    def _clean_chunk(content: str) -> str:
        content = re.sub(r'<\|?DSML\|?.*?>', '', content, flags=re.IGNORECASE)
        content = re.sub(r'</\|?DSML\|?.*?>', '', content, flags=re.IGNORECASE)
        return content

    @staticmethod
    def _event(event_type, data=None, **extra):
        payload = {"type": event_type, **extra}
        if data is not None:
            payload["data"] = data
        return json.dumps(payload, ensure_ascii=False)

    def _get_tool_status_text(self, tool_name):
        if tool_name == RAG_TOOL_NAME:
            return "🔍 **正在检索交通法规知识库...**\n\n"
        if "simulation" in tool_name:
            return "🔄 **正在生成电动车充电路径仿真推演...**\n\n"
        if "ev" in tool_name or "charge" in tool_name:
            return "🔄 **正在生成电动车充电路径规划报告...**\n\n"
        if "congestion" in tool_name:
            return "🔄 **正在生成城市拥堵体检报告...**\n\n"
        if "route" in tool_name:
            return "🔄 **正在规划出行方案...**\n\n"
        if "nearby" in tool_name:
            return "🔄 **正在搜索周边设施...**\n\n"
        return "🔄 **正在调用工具...**\n\n"

    @staticmethod
    def _build_iframe_block(tool_label, iframe_url):
        safe_label = str(tool_label or "工具")
        safe_url = str(iframe_url or "")
        return (
            f"<div class=\"tool-call-chip\">已调用工具：{safe_label}</div>\n"
            f"<iframe class=\"tool-report-frame\" src=\"{safe_url}\" "
            f"title=\"{safe_label}报告\" loading=\"lazy\"></iframe>\n\n"
        )

    # ==========================================================
    # RAG 分支
    # ==========================================================

    async def _run_rag(self, search_query, raw_query, history_text, result):
        """执行完整 RAG 流程；产出 SSE 事件，最终答案写入 result['answer']"""
        if not self.retrieval or not self.retrieval.has_index:
            msg = "抱歉，交通法规知识库尚未就绪（未上传文档或未配置 Embedding 模型），暂时无法进行法规检索。"
            result["answer"] = msg
            yield self._event("content", msg)
            return

        search_query = RetrievalService.strict_clean(search_query) or raw_query

        # 1. 语义缓存
        try:
            q_vec = await asyncio.to_thread(self.retrieval.embed_query, search_query)
        except Exception as e:
            logger.error(f"Embedding 失败: {e}")
            q_vec = None

        if q_vec is not None:
            cached_ans, cached_src = SemanticCache.lookup(q_vec)
            if cached_ans:
                logger.info("⚡ [缓存命中] 直接返回历史答案")
                Metrics.incr(ChatConstants.METRIC_CACHE_HITS)
                result["answer"] = cached_ans
                yield self._event("sources", cached_src)
                yield self._event("content", cached_ans)
                return

        # 2. 混合检索 + Rerank 截断
        final_docs = await asyncio.to_thread(self.retrieval.hybrid_search, search_query)
        if not final_docs:
            logger.info("❌ [防幻觉] 所有片段得分均低于阈值，判定为知识库无相关内容。")
            msg = "抱歉，根据目前的知识库，未找到与您描述完全匹配的交通法规条款。建议您提供更详细的关键词，或咨询当地交管部门。"
            result["answer"] = msg
            yield self._event("content", msg)
            return

        yield self._event("sources", final_docs)

        # 3. 知识图谱逻辑链
        graph_context = "暂无图谱逻辑关联"
        try:
            import jieba
            from app.services.graph_service import GraphService
            graph_data = GraphService(None).get_full_graph(self.db)
            relevant_triples = [
                f"{link['source']} -{link['value']}-> {link['target']}"
                for link in graph_data['links']
                if any(k in link['source'] or k in link['target'] for k in jieba.cut(search_query))
            ]
            if relevant_triples:
                graph_context = "\n".join(relevant_triples)
        except Exception as e:
            logger.warning(f"知识图谱提取异常: {e}")

        # 4. 生成回答
        context = "\n".join([f"[资料{i + 1}]: {d}" for i, d in enumerate(final_docs)])
        final_prompt = RAG_SYSTEM_PROMPT.format(
            context=context, graph_context=graph_context, history=history_text, query=raw_query
        )

        full_answer = ""
        async for chunk in self.rag_llm.astream(final_prompt):
            if chunk.content:
                full_answer += chunk.content
                yield self._event("content", chunk.content)

        result["answer"] = full_answer
        if q_vec is not None and full_answer:
            SemanticCache.store(search_query, q_vec, full_answer, final_docs)

    # ==========================================================
    # 主链路
    # ==========================================================

    async def chat_stream(self, query, session_id="default"):
        query = (query or "").strip()
        Metrics.incr(ChatConstants.METRIC_TOTAL_QUERIES)

        history_msgs, history_text = self._load_history(session_id, query)
        messages = [SystemMessage(content=AGENT_SYSTEM_PROMPT)]
        messages.extend(history_msgs)
        messages.append(HumanMessage(content=query))

        # 1. 意图路由（Tool Calling）
        try:
            agent_msg = await asyncio.wait_for(self.llm_with_tools.ainvoke(messages), timeout=45)
        except asyncio.TimeoutError:
            timeout_msg = "⚠️ 智能体处理超时，请稍后重试。"
            yield self._event("content", timeout_msg)
            yield self._event("done", full_answer=timeout_msg)
            return

        # 2. 无工具命中 -> 闲聊/直答
        if not agent_msg.tool_calls:
            full_answer = ""
            async for chunk in self.llm.astream(messages):
                content = self._clean_chunk(chunk.content or "")
                if not content:
                    continue
                full_answer += content
                yield self._event("content", content)
            yield self._event("done", full_answer=full_answer)
            return

        logger.info(f"🛠️ [Agent] 命中工具: {[t['name'] for t in agent_msg.tool_calls]}")
        messages.append(agent_msg)
        collected_answer = ""
        need_summary = False

        for tool_call in agent_msg.tool_calls:
            tool_name = tool_call["name"]
            tool_args = tool_call["args"] or {}
            yield self._event("content", self._get_tool_status_text(tool_name))

            # --- 分支 A：法规检索工具，由本服务内联执行完整 RAG ---
            if tool_name == RAG_TOOL_NAME:
                rag_result = {"answer": ""}
                search_q = str(tool_args.get("query") or query)
                async for event in self._run_rag(search_q, query, history_text, rag_result):
                    yield event
                collected_answer += rag_result["answer"] + "\n"
                messages.append(ToolMessage(content=rag_result["answer"][:2000],
                                            tool_call_id=tool_call["id"]))
                continue

            # --- 分支 B：地图/仿真工具 ---
            selected_tool = next((t for t in MAP_TOOLS if t.name == tool_name), None)
            if not selected_tool:
                messages.append(ToolMessage(content="工具不存在", tool_call_id=tool_call["id"]))
                continue

            try:
                tool_result_raw = await asyncio.wait_for(selected_tool.ainvoke(tool_args), timeout=30)
            except Exception as e:
                logger.error(f"tool call failed: {e}")
                messages.append(ToolMessage(content=f"工具调用失败: {str(e)}", tool_call_id=tool_call["id"]))
                need_summary = True
                continue

            tool_res_str = str(tool_result_raw)
            try:
                res_dict = json.loads(tool_res_str)
                if (
                    res_dict.get("display_type") == "iframe_report"
                    and res_dict.get("iframe_url")
                    and res_dict.get("text_data")
                ):
                    tool_label = res_dict.get("tool_label") or res_dict.get("tool_name") or "工具"
                    summary = str(res_dict["text_data"])
                    iframe_block = self._build_iframe_block(tool_label, res_dict.get("iframe_url"))
                    yield self._event("content", summary + "\n\n" + iframe_block)
                    collected_answer += summary + "\n"
                    messages.append(ToolMessage(content=summary, tool_call_id=tool_call["id"]))
                    continue
            except json.JSONDecodeError:
                pass

            messages.append(ToolMessage(content=tool_res_str, tool_call_id=tool_call["id"]))
            need_summary = True

        # 3. 工具已给出完整摘要/RAG 回答，直接结束，避免二次总结阶段卡顿
        if collected_answer.strip() and not need_summary:
            yield self._event("done", full_answer=collected_answer.strip())
            return

        # 4. 存在未格式化的工具结果 -> 二次总结
        full_answer = collected_answer
        async for chunk in self.llm.astream(messages):
            content = self._clean_chunk(chunk.content or "")
            if not content.strip():
                continue
            full_answer += content
            yield self._event("content", content)

        yield self._event("done", full_answer=full_answer)
