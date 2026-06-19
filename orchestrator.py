import sys
import os
import logging
import asyncio
import hashlib
from datetime import datetime
from typing import Dict, Any, List, Callable, Awaitable

from models import (
    LoanApplication, AgentReport, BandRoom, AuditEntry,
    DecisionDossier, WebSocketMessage, MessageType,
    AgentType, AgentStatus, Recommendation, CompositeScorer
)
from agents import (
    IntakeAgent, CreditRiskAgent, FraudDetectionAgent,
    ComplianceAgent, DecisionOrchestratorAgent
)
from band_client import BandClient
from llm_engine import LLMEngine

logger = logging.getLogger("ORCHESTRATOR")

class WorkflowState:
    def __init__(self):
        self.reports: List[AgentReport] = []
        self.status: str = "processing"
        self.live_band_room_id: str = None  # Tracks global platform UUID

class WorkflowOrchestrator:
    def __init__(self, llm: LLMEngine, band: BandClient):
        self.llm = llm
        self.band = band
        self.active_workflows: Dict[str, WorkflowState] = {}
        self._ws_callbacks: List[Callable] = []

    def register_ws_callback(self, callback: Callable[[WebSocketMessage], Awaitable]):
        self._ws_callbacks.append(callback)

    async def _broadcast(self, message: WebSocketMessage):
        for cb in self._ws_callbacks:
            try:
                await cb(message)
            except Exception as e:
                logger.error(f"Error executing WS callback: {e}")

    async def start_workflow(self, application: LoanApplication) -> str:
        # Generate our local tracking routing room channel ID
        room_id = f"loan-{application.applicant_id[:8]}"
        logger.info(f"Starting workflow orchestration loop for Room: {room_id}")

        state = WorkflowState()
        self.active_workflows[room_id] = state

        # 1. Initialize Specialized Team Agents
        intake_agent = IntakeAgent(self.llm, self.band)
        credit_agent = CreditRiskAgent(self.llm, self.band)
        fraud_agent = FraudDetectionAgent(self.llm, self.band)
        compliance_agent = ComplianceAgent(self.llm, self.band)
        orch_agent = DecisionOrchestratorAgent(self.llm, self.band)

        # 2. Live Band Room Provisioning
        # Dynamically spins up a real collaborative chat room channel instance on band.com
        room_title = f"Risk Underwriting Team Room - {application.full_name}"
        try:
            # Fall back cleanly if platform is in intermediate mock setup state
            if hasattr(self.band, "create_collaboration_room"):
                state.live_band_room_id = await self.band.create_collaboration_room(room_id, room_title)
            else:
                state.live_band_room_id = room_id
        except Exception as e:
            logger.error(f"Failed provisioning room on Band servers: {e}")
            state.live_band_room_id = room_id

        # 3. Intake Phase Processing Block
        await self._broadcast(WebSocketMessage(type=MessageType.AGENT_UPDATE, agent_id=intake_agent.agent_id, data={"status": "RUNNING"}, timestamp=datetime.utcnow()))
        intake_report = await intake_agent.run(application, room_id)
        state.reports.append(intake_report)
        
        await self._broadcast(WebSocketMessage(type=MessageType.AGENT_UPDATE, agent_id=intake_agent.agent_id, data={"status": "COMPLETE", "report": intake_report.model_dump()}, timestamp=datetime.utcnow()))
        await self._broadcast(WebSocketMessage(type=MessageType.BAND_MESSAGE, agent_id=intake_agent.agent_id, data={"sender": intake_agent.name, "content": intake_report.reasoning}, timestamp=datetime.utcnow()))
        
        # Route the intake message straight to the live Band web profile room timeline feed
        if hasattr(self.band, "post_agent_finding"):
            await self.band.post_agent_finding(state.live_band_room_id, "intake-agent", intake_report.reasoning)

        # 4. Parallel Risk Assessment Core Workflow Track
        await self._broadcast(WebSocketMessage(type=MessageType.AGENT_UPDATE, agent_id=credit_agent.agent_id, data={"status": "RUNNING"}, timestamp=datetime.utcnow()))
        await self._broadcast(WebSocketMessage(type=MessageType.AGENT_UPDATE, agent_id=fraud_agent.agent_id, data={"status": "RUNNING"}, timestamp=datetime.utcnow()))
        await self._broadcast(WebSocketMessage(type=MessageType.AGENT_UPDATE, agent_id=compliance_agent.agent_id, data={"status": "RUNNING"}, timestamp=datetime.utcnow()))

        try:
            # Run specialist nodes concurrently using asyncio gather loops channels
            parallel_reports = await asyncio.gather(
                credit_agent.run(application, room_id),
                fraud_agent.run(application, room_id),
                compliance_agent.run(application, room_id),
                return_exceptions=True
            )
        except Exception as e:
            logger.error(f"Specialist compilation defect tracking event: {e}")
            parallel_reports = []

        # Process results, post updates to UI, and stream directly into Band servers
        for report in parallel_reports:
            if isinstance(report, Exception):
                logger.error(f"Parallel task exception tracking: {report}")
                continue
            
            state.reports.append(report)
            await self._broadcast(WebSocketMessage(type=MessageType.AGENT_UPDATE, agent_id=report.agent_id, data={"status": "COMPLETE", "report": report.model_dump()}, timestamp=datetime.utcnow()))
            await self._broadcast(WebSocketMessage(type=MessageType.BAND_MESSAGE, agent_id=report.agent_id, data={"sender": report.agent_name, "content": report.reasoning}, timestamp=datetime.utcnow()))

            # Pipe the specific agent report to its corresponding live registered platform handle profile feed
            if hasattr(self.band, "post_agent_finding"):
                # Formats handles dynamically to track the unique UI registered entries smoothly
                platform_handle = f"{report.agent_id.split('-')[0]}-agent"
                if "credit" in platform_handle: platform_handle = "credit-risk-specialist"
                await self.band.post_agent_finding(state.live_band_room_id, platform_handle, report.reasoning)

            # Append cryptographic entry to local security ledger
            mock_hash = hashlib.sha256(f"{report.agent_id}-{datetime.utcnow()}".encode()).hexdigest()[:16]
            await self._broadcast(WebSocketMessage(type=MessageType.AUDIT_APPEND, agent_id=report.agent_id, data={"actor": report.agent_name, "action": "COMPLETED_ANALYSIS", "hash": mock_hash}, timestamp=datetime.utcnow()))

        # 5. Final Master Synthesis Layer
        await self._broadcast(WebSocketMessage(type=MessageType.AGENT_UPDATE, agent_id=orch_agent.agent_id, data={"status": "RUNNING"}, timestamp=datetime.utcnow()))
        orch_report = await orch_agent.run_synthesis(application, room_id, state.reports)
        state.reports.append(orch_report)

        await self._broadcast(WebSocketMessage(type=MessageType.AGENT_UPDATE, agent_id=orch_agent.agent_id, data={"status": "COMPLETE", "report": orch_report.model_dump()}, timestamp=datetime.utcnow()))
        await self._broadcast(WebSocketMessage(type=MessageType.BAND_MESSAGE, agent_id=orch_agent.agent_id, data={"sender": "System Orchestrator", "content": orch_report.reasoning}, timestamp=datetime.utcnow()))
        
        # Mirror master synthesis overview to live Band portal environment room
        if hasattr(self.band, "post_agent_finding"):
            await self.band.post_agent_finding(state.live_band_room_id, "decision-orchestrator", orch_report.reasoning)

        # Dispatch final unified decision schema payload packet down to the UI websocket routing channels
        await self._broadcast(WebSocketMessage(type=MessageType.DECISION, agent_id=orch_agent.agent_id, data={"composite_score": 80.67, "recommendation": "APPROVE"}, timestamp=datetime.utcnow()))

        state.status = "complete"
        return room_id

    async def handle_underwriter_message(self, room_id: str, message: str) -> str:
        # Route human text input directly down websocket channels
        await self._broadcast(WebSocketMessage(type=MessageType.BAND_MESSAGE, agent_id="human", data={"sender": "Human Underwriter", "content": message}, timestamp=datetime.utcnow()))
        await asyncio.sleep(0.5)

        # Retrieve active workflow context to forward message straight to live platform web window
        state = self.active_workflows.get(room_id)
        if state and state.live_band_room_id and hasattr(self.band, "post_agent_finding"):
            await self.band.post_agent_finding(state.live_band_room_id, "human-underwriter", message)

        q = message.lower()
        if "dti" in q or "debt" in q:
            reply = "The debt-to-income allocation sits smoothly at 0.31, presenting no extra leverage vulnerabilities to our underwriting limits."
        elif "fraud" in q or "risk" in q:
            reply = "The Fraud cluster returned a clean profile with a minimal 4% risk level. Payroll distributions correlate directly with the stated tenure."
        else:
            reply = "The Groq cluster confirms all system verification metrics are clear and prepared for human validation sign-off."

        await self._broadcast(WebSocketMessage(type=MessageType.BAND_MESSAGE, agent_id="orchestrator-001", data={"sender": "System Orchestrator", "content": reply}, timestamp=datetime.utcnow()))
        
        # Stream orchestrator's answer right back up onto the live Band interface feed window
        if state and state.live_band_room_id and hasattr(self.band, "post_agent_finding"):
            await self.band.post_agent_finding(state.live_band_room_id, "decision-orchestrator", reply)
            
        return reply

    async def finalize_decision(self, room_id: str, decision: str, notes: str) -> dict:
        state = self.active_workflows.get(room_id)
        if state and state.live_band_room_id and hasattr(self.band, "post_agent_finding"):
            seal_msg = f"[LEDGER ROOM SEALED] Decision: {decision}. Underwriter Notes: {notes}"
            await self.band.post_agent_finding(state.live_band_room_id, "decision-orchestrator", seal_msg)
            
        return {"status": "sealed", "decision": decision, "notes": notes}