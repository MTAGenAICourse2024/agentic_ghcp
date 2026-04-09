"""
🎯 WCS Skills Based Agentic Flows - MCP Edition
================================================
A demonstration of agentic AI using the Model Context Protocol (MCP)
to discover and execute skills.

This version uses a HYBRID approach:
- ChAI skills: Direct subprocess call (more reliable for long-running calls)
- Image2Mermaid: Direct subprocess call (more reliable for image processing)
- Other tools: MCP server via stdio transport

Run this client:
    streamlit run mcp_skills_client.py

Author: WCS Skills MCP Client
Date: February 2026
"""

import streamlit as st
import json
import asyncio
import re
import os
import sys
import subprocess
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Debug: Show proxy settings at startup
print(f"🔧 CLIENT STARTUP - Proxy settings:", flush=True)
print(f"   HTTP_PROXY: {os.environ.get('HTTP_PROXY', 'NOT SET')}", flush=True)
print(f"   http_proxy: {os.environ.get('http_proxy', 'NOT SET')}", flush=True)

# MCP SDK imports
from mcp import ClientSession
from mcp.client.stdio import stdio_client, StdioServerParameters

# LangGraph imports for stateful orchestration
from langgraph.graph import StateGraph, END
from typing import Annotated
import operator

# ============================================================================
# 📁 CONFIGURATION
# ============================================================================

MCP_SERVER_SCRIPT = Path(__file__).parent / "mcp_skills_server.py"
SKILLS_DIR = Path(__file__).parent / ".claude" / "skills"
PYTHON_EXECUTABLE = sys.executable

# Try to find MiniPython for skill execution
MINIPYTHON = r"C:\MiniPython\python.exe" if Path(r"C:\MiniPython\python.exe").exists() else sys.executable

# ============================================================================
# �️ DIRECT IMAGE2MERMAID SKILL (bypasses MCP for reliability)
# ============================================================================

def image2mermaid_direct(image_path: str, quick_mode: bool = True, diagram_type: str = "") -> Dict[str, Any]:
    """
    Convert an image to Mermaid diagram DIRECTLY via subprocess (not MCP).
    This is more reliable for image processing tasks.
    """
    import tempfile
    
    skill_script = SKILLS_DIR / "Doc2Md-image2mermaid" / "image2mermaid.py"
    
    if not skill_script.exists():
        return {"error": f"Skill not found at {skill_script}", "success": False}
    
    if not os.path.exists(image_path):
        return {"error": f"Image file not found: {image_path}", "success": False}
    
    # Create output directory
    output_dir = tempfile.mkdtemp(prefix="mermaid_")
    
    # Build command
    cmd = [MINIPYTHON, str(skill_script), image_path, "-o", output_dir]
    
    if quick_mode:
        cmd.append("-q")
    
    if diagram_type:
        cmd.extend(["-t", diagram_type])
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            cwd=str(Path(__file__).parent)
        )
        
        # Look for generated mermaid files
        mermaid_files = list(Path(output_dir).glob("*.mermaid")) + list(Path(output_dir).glob("*.md"))
        
        if mermaid_files:
            with open(mermaid_files[0], 'r', encoding='utf-8') as f:
                mermaid_content = f.read()
            
            return {
                "success": True,
                "mermaid_code": mermaid_content,
                "output_file": str(mermaid_files[0]),
                "image_path": image_path
            }
        else:
            return {
                "success": False,
                "error": "No mermaid output generated",
                "stderr": result.stderr
            }
            
    except subprocess.TimeoutExpired:
        return {"error": "Image2Mermaid timed out (120s)", "success": False}
    except Exception as e:
        return {"error": str(e), "success": False}

# ============================================================================
# 📚 EDUCATIONAL INTRO
# ============================================================================

INTRO_TEXT = """
## 🔌 Model Context Protocol (MCP) Edition

This demo uses the **real MCP protocol** to communicate with skills:

### MCP Architecture:
```
┌──────────────────┐                      ┌──────────────────┐
│   Streamlit UI   │                      │   MCP Server     │
│   (MCP Client)   │◄────── stdio ──────►│   (Skills)       │
└──────────────────┘                      └──────────────────┘
        │                                         │
        │  1. tools/list                          │
        │────────────────────────────────────────►│
        │◄─── [image2mermaid, weather, ...]────│
        │                                         │
        │  2. tools/call {name, arguments}        │
        │────────────────────────────────────────►│
        │◄─── {result}───────────────────────────│
```

### MCP Benefits:
- **Standardized Protocol**: Any MCP client can use these skills
- **Tool Discovery**: Client discovers available tools at runtime
- **Type Safety**: JSON Schema validation for parameters
- **Extensibility**: Add new skills without changing the client
"""

# ============================================================================
# 🔌 MCP CLIENT
# ============================================================================

class MCPSkillsClient:
    """MCP Client that connects to the WCS Skills Server"""
    
    def __init__(self):
        self.session: Optional[ClientSession] = None
        self.tools: List[Dict] = []
        self._connected = False

    async def __aenter__(self):
        """Support async with MCPSkillsClient() as client:"""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Cleanup on exit."""
        self._connected = False
        self.session = None
        return False
    
    async def connect(self) -> bool:
        """Connect to the MCP server and discover tools"""
        try:
            server_params = StdioServerParameters(
                command=PYTHON_EXECUTABLE,
                args=[str(MCP_SERVER_SCRIPT)],
                env={**os.environ}
            )
            
            # Create the client connection
            async with stdio_client(server_params) as (read, write):
                async with ClientSession(read, write) as session:
                    self.session = session
                    
                    # Initialize the connection
                    await session.initialize()
                    
                    # Discover tools
                    tools_response = await session.list_tools()
                    self.tools = [
                        {
                            "name": tool.name,
                            "description": tool.description,
                            "inputSchema": tool.inputSchema
                        }
                        for tool in tools_response.tools
                    ]
                    
                    self._connected = True
                    return True
                    
        except Exception as e:
            st.error(f"Failed to connect to MCP server: {e}")
            return False
    
    async def call_tool(self, tool_name: str, arguments: Dict) -> Dict:
        """
        Call a tool - uses DIRECT call for image2mermaid, MCP for others.
        
        image2mermaid is called directly via subprocess for reliability
        (MCP can timeout on long-running calls).
        """
        # DIRECT CALL for image2mermaid (more reliable for image processing)
        if tool_name == "image2mermaid":
            return image2mermaid_direct(
                arguments.get("image_path", ""),
                arguments.get("quick_mode", True),
                arguments.get("diagram_type", "")
            )
        
        # MCP CALL for all other tools
        try:
            server_params = StdioServerParameters(
                command=PYTHON_EXECUTABLE,
                args=[str(MCP_SERVER_SCRIPT)],
                env={**os.environ}
            )
            
            async with stdio_client(server_params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    
                    # Call the tool via MCP
                    result = await asyncio.wait_for(
                        session.call_tool(tool_name, arguments),
                        timeout=120.0
                    )
                    
                    # Parse the result
                    if result.content:
                        for content in result.content:
                            if hasattr(content, 'text'):
                                return json.loads(content.text)
                    
                    return {"error": "No result returned", "success": False}
                    
        except asyncio.TimeoutError:
            return {"error": "MCP call timed out (120s)", "success": False}
        except Exception as e:
            return {"error": str(e), "success": False}
    
    async def discover_tools(self) -> List[Dict]:
        """Discover available tools from the MCP server"""
        try:
            server_params = StdioServerParameters(
                command=PYTHON_EXECUTABLE,
                args=[str(MCP_SERVER_SCRIPT)],
                env={**os.environ}
            )
            
            async with stdio_client(server_params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools_response = await session.list_tools()
                    
                    return [
                        {
                            "name": tool.name,
                            "description": tool.description,
                            "inputSchema": tool.inputSchema
                        }
                        for tool in tools_response.tools
                    ]
                    
        except Exception as e:
            st.error(f"Failed to discover tools: {e}")
            return []


# ============================================================================
# � LANGGRAPH ORCHESTRATION STATE
# ============================================================================

from typing import TypedDict

class AgentState(TypedDict):
    """State maintained throughout the LangGraph workflow"""
    user_input: str
    messages: Annotated[List[str], operator.add]
    current_step: int
    max_steps: int
    tools_used: Annotated[List[str], operator.add]
    tool_results: Annotated[List[Dict], operator.add]
    intermediate_data: Dict[str, Any]
    needs_more_info: bool
    final_answer: str
    error: Optional[str]
    success: bool


# ============================================================================
# �🧠 AGENTIC ROUTER (Routes to MCP tools)
# ============================================================================

class MCPRouter:
    """Routes natural language to MCP tools"""
    
    def __init__(self, tools: List[Dict]):
        self.tools = {t["name"]: t for t in tools}
        self.routing_patterns = self._build_patterns()
    
    def _build_patterns(self) -> List[Dict]:
        """Build routing patterns for natural language"""
        return [
            # High priority: Specific conversions
            {
                "tool": "image2mermaid",
                "patterns": [
                    r"(?:convert|turn|transform).*(?:image|picture|diagram).*(?:to|into)\s*mermaid",
                    r"mermaid.*(?:from|of).*(?:image|picture|diagram)",
                    r"(?:image|picture|diagram).*(?:to|into).*mermaid",
                    r"image2mermaid",
                ],
                "extract": lambda text: self._extract_image_path(text)
            },
            # High priority: Packing queries - convert to weather search for chaining
            {
                "tool": "web_search",
                "patterns": [
                    r"\b(?:pack|packing|bring|wear|take|need)\b.*\b(?:for|to|in)\b",
                    r"what\s+(?:should|do)\s+I\s+(?:pack|bring|wear|take)",
                    r"(?:trip|travel|going)\s+to\b.*\b(?:pack|bring|wear)",
                ],
                "extract": lambda text: {"query": self._convert_packing_to_weather(text), "num_results": 5}
            },
            # High priority: Weather queries (before web search)
            {
                "tool": "web_search",
                "patterns": [
                    r"\b(?:weather|temperature|forecast|rain|sunny|cloudy|wetaher)\b",
                    r"what'?s?\s+the\s+(?:weather|temperature)",
                    r"(?:how|what)\s+(?:hot|cold|warm)",
                ],
                "extract": lambda text: {"query": text, "num_results": 5}
            },
            # Medium priority: Weather questions
            {
                "tool": "web_search",
                "patterns": [
                    r"\b(?:weather|temperature|forecast|rain|sunny|cloudy|wetaher)\b",
                    r"what'?s?\s+the\s+(?:weather|temperature)",
                    r"(?:how|what)\s+(?:hot|cold|warm)",
                ],
                "extract": lambda text: {"query": text, "num_results": 5}
            },
            {
                "tool": "calculator",
                "patterns": [
                    r"calculate\s+(.+)",
                    r"compute\s+(.+)",
                    r"(\d+\s*[\+\-\*\/]\s*\d+)",
                ],
                "extract": lambda text: {"expression": self._extract_math(text)}
            },
            {
                "tool": "text_analyzer",
                "patterns": [
                    r"analyze.*(?:text|sentence)",
                    r"sentiment",
                    r"(?:word|character)\s+count",
                ],
                "extract": lambda text: {"text": text, "analysis_type": self._detect_analysis(text)}
            },
            # Low priority: General web search (catch-all, but exclude Intel topics)
            {
                "tool": "web_search",
                "patterns": [
                    r"search\s+(?:for|about|the\s+web|online|google|internet)",
                    r"(?:who|what|when|where|why|how)\s+(?:is|are|was|were|did|does|do)",
                    r"(?:tell me about|look up|find information)",
                    r"(?:definition|meaning|history|capital|population)\s+of",
                ],
                "extract": lambda text: {"query": text, "num_results": 5}
            },
        ]
    
    def _extract_image_path(self, text: str) -> Dict:
        """Extract image path from text"""
        patterns = [
            r'["\']([^"\']+\.(?:png|jpg|jpeg|gif|bmp))["\']',
            r'(\S+\.(?:png|jpg|jpeg|gif|bmp))',
            r'([A-Za-z]:\\[^\s]+\.(?:png|jpg|jpeg|gif|bmp))',
        ]
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return {"image_path": match.group(1), "quick_mode": True}
        return {"image_path": "", "quick_mode": True}
    
    def _extract_math(self, text: str) -> str:
        """Extract math expression"""
        match = re.search(r'[\d\s\+\-\*\/\.\(\)]+', text)
        return match.group().strip() if match else "0"
    
    def _convert_packing_to_weather(self, text: str) -> str:
        """Convert a packing query to a weather query for the web search"""
        import re
        text_lower = text.lower()
        
        print(f"🎒 PACKING->WEATHER: Input='{text}'", flush=True)
        
        # Try to extract the DESTINATION from the query
        location = None
        
        # Strategy: try increasingly broad patterns, pick the last match (usually the destination)
        for pattern in [
            # "pack for a trip to London" / "bring to Paris" / "wear in Tokyo" — capture after last to/in/for
            r'(?:to|in|for)\s+([A-Za-z][A-Za-z\s]*?)(?:\s+(?:next|this|today|tomorrow|in\s+\d)|\s*[,\?\!]|$)',
            # "packing for Hawaii" — capture after for/to/in (fallback)
            r'(?:for|to|in)\s+([A-Za-z][A-Za-z\s]*?)(?:\s*[,\?\!]|$)',
        ]:
            # Use findall to get ALL matches, then pick the best (last) one
            matches = re.findall(pattern, text_lower)
            if matches:
                # Take the last match — in "pack for a trip to London", "to London" is last
                candidate = matches[-1].strip()
                print(f"🎒 PACKING->WEATHER: Pattern matched, raw candidate='{candidate}'", flush=True)
                # Remove filler words that aren't part of a city name
                for word in ['my', 'the', 'a', 'an', 'trip', 'vacation', 'visit',
                             'pack', 'packing', 'bring', 'wear', 'take', 'need',
                             'stuff', 'things', 'clothes', 'items']:
                    candidate = re.sub(rf'\b{word}\b', '', candidate).strip()
                # Collapse multiple spaces
                candidate = re.sub(r'\s+', ' ', candidate).strip()
                if candidate and len(candidate) > 1:
                    location = candidate
                    break
        
        if location:
            result = f"weather in {location}"
        else:
            result = f"weather forecast {text}"
        
        print(f"🎒 PACKING->WEATHER: Output='{result}'", flush=True)
        return result
    
    def _extract_requirements(self, text: str) -> Dict:
        """Extract requirements query and determine product type"""
        text_lower = text.lower()
        
        # Determine product type
        if "wifi" in text_lower or "wi-fi" in text_lower or "802.11" in text_lower:
            product_type = "wifi"
        elif "bluetooth" in text_lower or "bt" in text_lower or "ble" in text_lower:
            product_type = "bluetooth"
        else:
            product_type = "general"
        
        return {"query": text, "product_type": product_type}
    
    def _detect_analysis(self, text: str) -> str:
        """Detect analysis type"""
        if "sentiment" in text.lower():
            return "sentiment"
        elif "keyword" in text.lower():
            return "keywords"
        return "summary"
    
    def route(self, user_input: str) -> Optional[Dict]:
        """Route input to appropriate tool"""
        user_lower = user_input.lower()
        
        for route in self.routing_patterns:
            for pattern in route["patterns"]:
                if re.search(pattern, user_lower):
                    arguments = route["extract"](user_input)
                    print(f"🔀 ROUTER: Pattern '{pattern}' matched", flush=True)
                    print(f"🔀 ROUTER: Tool='{route['tool']}', Args={arguments}", flush=True)
                    return {
                        "tool": route["tool"],
                        "arguments": arguments,
                        "confidence": "high"
                    }
        
        # Fallback: use web search for any question not matched
        if "?" in user_input or user_lower.startswith(("what", "who", "when", "where", "why", "how")):
            print(f"🔀 ROUTER: Fallback to web_search", flush=True)
            return {
                "tool": "web_search",
                "arguments": {"query": user_input, "num_results": 5},
                "confidence": "low"
            }
        
        return None


# ============================================================================
# 🔄 LANGGRAPH WORKFLOW ORCHESTRATOR
# ============================================================================

class LangGraphOrchestrator:
    """
    Intelligent stateful orchestration using LangGraph.
    
    This orchestrator:
    1. Analyzes user intent
    2. Plans multi-step execution
    3. Executes tools with validation
    4. Chains tool results intelligently
    5. Retries on failure
    6. Synthesizes final responses
    """
    
    def __init__(self, mcp_client: 'MCPSkillsClient', router: MCPRouter):
        self.mcp_client = mcp_client
        self.router = router
        self.workflow = self._build_workflow()
    
    def _build_workflow(self) -> StateGraph:
        """Build the LangGraph workflow"""
        workflow = StateGraph(AgentState)
        
        # Define nodes
        workflow.add_node("analyze", self.analyze_intent)
        workflow.add_node("plan", self.plan_execution)
        workflow.add_node("execute", self.execute_tool)
        workflow.add_node("validate", self.validate_result)
        workflow.add_node("chain", self.chain_next_tool)
        workflow.add_node("synthesize", self.synthesize_response)
        
        # Define edges
        workflow.set_entry_point("analyze")
        workflow.add_edge("analyze", "plan")
        workflow.add_edge("plan", "execute")
        workflow.add_conditional_edges(
            "execute",
            self.should_validate,
            {
                "validate": "validate",
                "synthesize": "synthesize",
                "error": END
            }
        )
        workflow.add_conditional_edges(
            "validate",
            self.should_continue,
            {
                "chain": "chain",
                "retry": "execute",
                "synthesize": "synthesize",
                "error": END
            }
        )
        workflow.add_edge("chain", "execute")
        workflow.add_edge("synthesize", END)
        
        return workflow.compile()
    
    def analyze_intent(self, state: AgentState) -> AgentState:
        """Analyze user intent and extract key information"""
        user_input = state["user_input"]
        
        # Analyze the intent
        state["messages"] = [f"🔍 Analyzing: '{user_input}'"]
        state["current_step"] = 1
        state["max_steps"] = 5
        state["tools_used"] = []
        state["tool_results"] = []
        state["intermediate_data"] = {}
        state["needs_more_info"] = False
        state["final_answer"] = ""
        state["error"] = None
        state["success"] = False
        
        # Check if it's a multi-step query
        if any(keyword in user_input.lower() for keyword in ["then", "and then", "after that", "also", "followed by"]):
            state["intermediate_data"]["multi_step"] = True
            state["messages"] = [f"🎯 Detected multi-step request"]
        
        return state
    
    def plan_execution(self, state: AgentState) -> AgentState:
        """Plan the execution strategy"""
        routing = self.router.route(state["user_input"])
        
        if routing:
            state["intermediate_data"]["routing"] = routing
            state["messages"] = [f"📋 Planned: Use tool '{routing['tool']}'"]
        else:
            state["error"] = "Could not route to any tool"
            state["success"] = False
        
        return state
    
    async def execute_tool(self, state: AgentState) -> AgentState:
        """Execute the planned tool"""
        routing = state["intermediate_data"].get("routing")
        
        if not routing:
            state["error"] = "No routing information"
            return state
        
        tool_name = routing["tool"]
        arguments = routing["arguments"]
        
        state["messages"] = [f"⚙️ Executing: {tool_name}"]
        state["tools_used"] = [tool_name]
        
        try:
            # Execute via MCP client
            result = await self.mcp_client.call_tool(tool_name, arguments)
            
            state["tool_results"] = [{
                "tool": tool_name,
                "result": result,
                "timestamp": datetime.now().isoformat()
            }]
            
            if result.get("success"):
                state["intermediate_data"]["last_result"] = result
            else:
                state["error"] = result.get("error", "Unknown error")
            
        except Exception as e:
            state["error"] = str(e)
        
        return state
    
    def should_validate(self, state: AgentState) -> str:
        """Decide if we should validate the result"""
        if state.get("error"):
            return "error"
        if state["tool_results"] and state["tool_results"][-1]["result"].get("success"):
            return "validate"
        return "synthesize"
    
    def validate_result(self, state: AgentState) -> AgentState:
        """Validate the tool execution result"""
        last_result = state["tool_results"][-1]["result"]
        
        # Check result quality
        if last_result.get("success"):
            state["messages"] = ["✅ Result validated successfully"]
            state["success"] = True
        else:
            state["messages"] = ["⚠️ Result validation failed"]
            # Could trigger retry here
        
        return state
    
    def should_continue(self, state: AgentState) -> str:
        """Decide next step after validation"""
        # Check if we need to chain packing recommendations after weather
        last_tool = state["tools_used"][-1] if state["tools_used"] else ""
        user_input_lower = state["user_input"].lower()
        
        # If user asked about packing after a weather-related search, chain to packing_recommender
        # Chain even if web_search failed — packing_recommender can still provide general advice
        if (last_tool == "web_search" and 
            state["tool_results"] and 
            any(keyword in user_input_lower for keyword in ["pack", "bring", "wear", "take", "need"])):
            state["intermediate_data"]["chain_to"] = "packing_recommender"
            # Clear the error so retry doesn't preempt chaining
            state["error"] = None
            return "chain"
        
        # Check if we need to chain another tool (multi-step)
        if state["intermediate_data"].get("multi_step") and state["current_step"] < state["max_steps"]:
            return "chain"
        
        # Check if we should retry on error (but not if we already decided to chain)
        if state.get("error") and state["current_step"] < 3:
            return "retry"
        
        # Otherwise synthesize final response
        return "synthesize"
    
    async def chain_next_tool(self, state: AgentState) -> AgentState:
        """Plan and execute the next tool in a chain"""
        state["current_step"] += 1
        state["messages"] = [f"🔗 Chaining to next step {state['current_step']}"]
        
        # Check if we have a specific chain target
        chain_to = state["intermediate_data"].get("chain_to")
        
        if chain_to == "packing_recommender":
            # Extract weather data from previous result
            last_result = state["tool_results"][-1]["result"] if state["tool_results"] else {}
            weather_text = ""
            destination = ""
            web_search_succeeded = last_result.get("success", False)
            
            # Try to extract destination from user's original query
            user_input_lower = state["user_input"].lower()
            import re as _re
            dest_match = _re.search(
                r'(?:weather|temperature|forecast)\s+(?:in|at|for)\s+([A-Za-z\s]+?)(?:\s*[,\?]|\s+today|\s+tomorrow|\s+what|\s+and|$)',
                user_input_lower
            )
            if dest_match:
                destination = dest_match.group(1).strip().title()
            
            # Check for structured weather_data first (from wttr.in)
            if web_search_succeeded and "weather_data" in last_result:
                wd = last_result["weather_data"]
                weather_text = f"Location: {wd.get('location', '')}. "
                weather_text += f"Temperature: {wd.get('temp_f', wd.get('temp_c', ''))}°F. "
                weather_text += f"Condition: {wd.get('condition', '')}. "
                weather_text += f"Humidity: {wd.get('humidity', '')}%. "
                weather_text += f"Wind: {wd.get('wind_kmph', '')} km/h."
                destination = wd.get('location', destination)
                print(f"🌡️ Extracted structured weather: {weather_text}", flush=True)
            # Extract weather info from search results
            elif web_search_succeeded and "results" in last_result:
                for result in last_result.get("results", [])[:3]:
                    weather_text += f"{result.get('title', '')}: {result.get('snippet', '')} "
                print(f"🔍 Extracted search weather: {weather_text[:200]}...", flush=True)
            else:
                # Web search failed — provide fallback so packing_recommender can still give general advice
                weather_text = f"Weather data unavailable for {destination or 'the destination'}. Please provide general packing recommendations."
                print(f"⚠️ Web search failed, using fallback weather text for packing_recommender", flush=True)
            
            # Call packing recommender with weather data
            state["messages"] = ["🎒 Generating packing recommendations based on weather..."]
            print(f"📦 Calling packing_recommender with weather: {weather_text[:300]}", flush=True)
            
            try:
                packing_result = await self.mcp_client.call_tool("packing_recommender", {
                    "weather_data": weather_text[:500],
                    "destination": destination,
                    "trip_duration": "1 day"
                })
                
                state["tool_results"].append({
                    "tool": "packing_recommender",
                    "result": packing_result,
                    "timestamp": datetime.now().isoformat()
                })
                
                state["tools_used"].append("packing_recommender")
                state["intermediate_data"]["last_result"] = packing_result
                
                if packing_result.get("success"):
                    state["success"] = True
                
            except Exception as e:
                state["error"] = f"Chaining error: {str(e)}"
        
        return state
    
    def synthesize_response(self, state: AgentState) -> AgentState:
        """Synthesize final response from all tool results"""
        if state["tool_results"]:
            # Check if this was a chained execution (multiple tools)
            if len(state["tool_results"]) > 1:
                # Build a combined response showing the chain relationship
                combined_response = {
                    "chained_execution": True,
                    "chain_summary": f"🔗 Executed {len(state['tool_results'])} tools in sequence",
                    "tool_sequence": [tr["tool"] for tr in state["tool_results"]],
                    "results": []
                }
                
                for i, tr in enumerate(state["tool_results"]):
                    step_result = {
                        "step": i + 1,
                        "tool": tr["tool"],
                        "data": tr["result"]
                    }
                    combined_response["results"].append(step_result)
                
                state["final_answer"] = json.dumps(combined_response, indent=2)
                state["success"] = True
            else:
                last_result = state["tool_results"][-1]["result"]
                
                if last_result.get("success"):
                    state["final_answer"] = json.dumps(last_result, indent=2)
                    state["success"] = True
                else:
                    state["final_answer"] = f"Error: {last_result.get('error', 'Unknown error')}"
                    state["success"] = False
        else:
            state["final_answer"] = "No results to synthesize"
            state["success"] = False
        
        state["messages"] = ["🎯 Response synthesized"]
        return state
    
    async def orchestrate(self, user_input: str) -> Dict[str, Any]:
        """Main orchestration entry point"""
        initial_state: AgentState = {
            "user_input": user_input,
            "messages": [],
            "current_step": 0,
            "max_steps": 5,
            "tools_used": [],
            "tool_results": [],
            "intermediate_data": {},
            "needs_more_info": False,
            "final_answer": "",
            "error": None,
            "success": False
        }
        
        # Note: LangGraph's async execution needs proper handling
        # For now, we'll execute synchronously for simplicity
        final_state = initial_state
        
        # Execute workflow steps manually (LangGraph doesn't support async nodes well)
        final_state = self.analyze_intent(final_state)
        final_state = self.plan_execution(final_state)
        
        if not final_state.get("error"):
            final_state = await self.execute_tool(final_state)
            
            if self.should_validate(final_state) == "validate":
                final_state = self.validate_result(final_state)
            
            # Check if we should chain to another tool
            chain_decision = self.should_continue(final_state)
            print(f"🔗 Chain decision: {chain_decision}", flush=True)
            print(f"   Last tool: {final_state['tools_used'][-1] if final_state['tools_used'] else 'None'}", flush=True)
            print(f"   User input contains pack keywords: {any(k in final_state['user_input'].lower() for k in ['pack', 'bring', 'wear', 'take', 'need'])}", flush=True)
            
            if chain_decision == "chain":
                print(f"✅ CHAINING to packing_recommender!", flush=True)
                final_state = await self.chain_next_tool(final_state)
            
            final_state = self.synthesize_response(final_state)
        
        return {
            "success": final_state["success"],
            "messages": final_state["messages"],
            "tools_used": final_state["tools_used"],
            "tool_results": final_state["tool_results"],
            "final_answer": final_state["final_answer"],
            "error": final_state.get("error")
        }


# ============================================================================
# 🎨 STREAMLIT UI
# ============================================================================

def display_mcp_tools(tools: List[Dict]):
    """Display MCP tools with their schemas"""
    st.markdown("### 🔌 MCP Tools (Discovered from Server)")
    
    for tool in tools:
        with st.expander(f"🔧 {tool['name']}", expanded=False):
            st.markdown(f"**Description:** {tool['description']}")
            st.markdown("**Input Schema:**")
            st.json(tool['inputSchema'])


def run_async(coro):
    """Run async function in Streamlit"""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def main():
    st.set_page_config(
        page_title="🔌 WCS Skills - MCP Edition",
        page_icon="🔌",
        layout="wide",
        initial_sidebar_state="expanded"
    )
    
    # Dark theme CSS
    st.markdown("""
        <style>
        .stApp {
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
        }
        .stApp h1 { color: #F5DEB3 !important; }
        .stApp h2, .stApp h3, .stApp h4 { color: #FAEBD7 !important; }
        .stButton>button {
            background: linear-gradient(90deg, #9b59b6 0%, #3498db 100%);
            color: white !important;
            border: none;
        }
        .mcp-badge {
            background: linear-gradient(90deg, #9b59b6, #3498db);
            padding: 5px 15px;
            border-radius: 20px;
            color: white;
            font-weight: bold;
        }
        </style>
    """, unsafe_allow_html=True)
    
    # Initialize MCP client
    mcp_client = MCPSkillsClient()
    
    # Initialize session state
    if "mcp_tools" not in st.session_state:
        st.session_state.mcp_tools = []
    if "conversation_history" not in st.session_state:
        st.session_state.conversation_history = []
    if "use_langgraph" not in st.session_state:
        st.session_state.use_langgraph = True
    
    # Sidebar
    with st.sidebar:
        st.markdown("## 🔌 MCP Edition")
        st.markdown('<span class="mcp-badge">Real MCP Protocol</span>', unsafe_allow_html=True)
        st.markdown("---")
        
        # Discover tools button
        if st.button("🔍 Discover MCP Tools"):
            with st.spinner("Connecting to MCP server..."):
                tools = run_async(mcp_client.discover_tools())
                if tools:
                    st.session_state.mcp_tools = tools
                    st.success(f"✅ Found {len(tools)} tools!")
                else:
                    st.error("Failed to discover tools")
        
        if st.session_state.mcp_tools:
            st.markdown(f"**Tools discovered:** {len(st.session_state.mcp_tools)}")
            for tool in st.session_state.mcp_tools:
                st.markdown(f"- `{tool['name']}`")
        
        st.markdown("---")
        st.markdown("### 💡 Examples:")
        
        examples = [
            "Convert image to mermaid: C:\\path\\diagram.png",
            "What is the weather in Tokyo?",
            "Plan packing for a trip to London",
            "Calculate 256 * 4 + 128",
            "What is the capital of France?",
            "Who invented the light bulb?",
        ]
        
        for ex in examples:
            if st.button(f"📝 {ex[:30]}...", key=f"ex_{ex[:15]}"):
                st.session_state.example_prompt = ex
                st.rerun()
        
        st.markdown("---")
        
        # LangGraph toggle
        st.markdown("### ⚙️ Orchestration Mode")
        st.session_state.use_langgraph = st.checkbox(
            "🔄 Use LangGraph Orchestration",
            value=st.session_state.use_langgraph,
            help="Enable intelligent stateful workflow with multi-step reasoning, validation, and chaining"
        )
        
        if st.session_state.use_langgraph:
            st.success("✨ LangGraph Active: Intelligent orchestration enabled")
        else:
            st.info("🔌 Direct MCP: Simple tool routing")
        
        st.markdown("---")
        if st.button("🗑️ Clear"):
            st.session_state.conversation_history = []
            st.rerun()
    
    # Main content
    st.title("🔌 WCS Skills Based Agentic Flows")
    st.markdown("### MCP Edition - Real Model Context Protocol")
    
    # MCP indicator
    col1, col2, col3 = st.columns([2, 1, 2])
    with col2:
        st.markdown("""
        <div style='text-align: center; padding: 10px; 
                    background: linear-gradient(90deg, #9b59b6, #3498db);
                    border-radius: 10px; color: white;'>
            <strong>🔌 MCP Protocol Active</strong>
        </div>
        """, unsafe_allow_html=True)
    
    # Introduction
    with st.expander("📚 About MCP (Click to Learn)", expanded=False):
        st.markdown(INTRO_TEXT)
    
    # Display discovered tools
    if st.session_state.mcp_tools:
        display_mcp_tools(st.session_state.mcp_tools)
    else:
        st.info("👆 Click 'Discover MCP Tools' in the sidebar to connect to the MCP server")
    
    st.markdown("---")
    
    # Chat interface
    st.markdown("## 💬 Chat with MCP Agent")
    
    initial_value = st.session_state.pop("example_prompt", "")
    
    user_input = st.text_area(
        "Your request:",
        value=initial_value,
        placeholder="e.g., What is the weather in Tokyo?",
        height=80
    )
    
    col1, col2 = st.columns([1, 5])
    with col1:
        execute_btn = st.button("🚀 Execute via MCP", type="primary")
    
    if execute_btn and user_input and st.session_state.mcp_tools:
        # Create router with discovered tools
        router = MCPRouter(st.session_state.mcp_tools)
        
        # Choose execution mode: LangGraph orchestration or direct MCP
        if st.session_state.use_langgraph:
            st.markdown("### 🔄 LangGraph Orchestration")
            
            with st.spinner("🤖 Orchestrating with LangGraph..."):
                orchestrator = LangGraphOrchestrator(mcp_client, router)
                orchestration_result = run_async(orchestrator.orchestrate(user_input))
            
            # Display orchestration flow
            with st.expander("📊 Orchestration Flow", expanded=True):
                for msg in orchestration_result.get("messages", []):
                    st.markdown(f"- {msg}")
                
                if orchestration_result.get("tools_used"):
                    st.markdown("**Tools Used:**")
                    for tool in orchestration_result["tools_used"]:
                        st.markdown(f"  - `{tool}`")
            
            # Extract the final result
            if orchestration_result["tool_results"]:
                result = orchestration_result["tool_results"][-1]["result"]
                routing = {"tool": orchestration_result["tools_used"][-1], "arguments": {}}
            else:
                result = {"error": orchestration_result.get("error", "No results"), "success": False}
                routing = None
            
            st.markdown("### 📤 Final Response")
        else:
            # Direct MCP routing (original behavior)
            routing = router.route(user_input)
            
            if routing:
                st.markdown("### 🧠 MCP Routing")
                st.info(f"**Tool:** `{routing['tool']}` | **Arguments:** {json.dumps(routing['arguments'])}")
                
                with st.spinner(f"🔌 Calling MCP tool: {routing['tool']}..."):
                    result = run_async(mcp_client.call_tool(routing['tool'], routing['arguments']))
                
                st.markdown("### 📤 MCP Response")
            else:
                result = None
        
        if routing and result:
            
            if result.get("success"):
                # Format based on tool
                if routing['tool'] == "image2mermaid":
                    st.success("✅ Converted to Mermaid!")
                    
                    mermaid_code = result.get("mermaid_code", "")
                    
                    # Display rendered Mermaid diagram
                    st.markdown("### 🎨 Rendered Diagram")
                    mermaid_html = f"""
                    <div class="mermaid">
                    {mermaid_code}
                    </div>
                    <script type="module">
                      import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.esm.min.mjs';
                      mermaid.initialize({{ startOnLoad: true, theme: 'dark' }});
                    </script>
                    """
                    st.components.v1.html(mermaid_html, height=600, scrolling=True)
                    
                    # Also show the code
                    st.markdown("### 📝 Mermaid Code")
                    st.code(mermaid_code, language="mermaid")
                    
                elif routing['tool'].startswith("chai_"):
                    st.success(f"✅ Response from {result.get('usecase', 'ChAI')}")
                    st.markdown(result.get("response", ""))
                    
                elif routing['tool'] == "calculator":
                    st.success(f"🔢 {result.get('expression')} = **{result.get('result')}**")
                    
                elif routing['tool'] == "text_analyzer":
                    st.success("📊 Analysis Complete")
                    col1, col2 = st.columns(2)
                    with col1:
                        st.metric("Words", result.get('word_count'))
                    with col2:
                        st.metric("Characters", result.get('character_count'))
                    if 'sentiment' in result:
                        st.write(f"**Sentiment:** {result['sentiment']}")
                
                elif routing['tool'] == "web_search":
                    st.success(f"🌐 Web Search: Found {result.get('num_results', 0)} results")
                    st.markdown("**Search Results:**")
                    
                    for i, r in enumerate(result.get('results', [])[:5], 1):
                        with st.container():
                            st.markdown(f"**{i}. [{r.get('title', 'No title')}]({r.get('url', '#')})**")
                            st.markdown(f"_{r.get('snippet', 'No description')}_")
                            st.markdown("---")
                
                with st.expander("Raw MCP Response"):
                    st.json(result)
            else:
                st.error(f"❌ Error: {result.get('error')}")
            
            # Add to history
            st.session_state.conversation_history.append({
                "input": user_input,
                "tool": routing['tool'],
                "success": result.get("success", False),
                "timestamp": datetime.now().strftime("%H:%M:%S"),
                "orchestrated": st.session_state.use_langgraph
            })
        elif not routing:
            st.warning("🤔 Could not route to any MCP tool")
    
    elif execute_btn and not st.session_state.mcp_tools:
        st.warning("Please discover MCP tools first (sidebar button)")
    
    # History
    if st.session_state.conversation_history:
        st.markdown("---")
        st.markdown("### 📜 MCP Call History")
        for entry in reversed(st.session_state.conversation_history[-5:]):
            status = "✅" if entry['success'] else "❌"
            mode = "🔄" if entry.get('orchestrated') else "🔌"
            st.markdown(f"**{entry['timestamp']}** | {status} {mode} `{entry['tool']}`: {entry['input'][:50]}...")
    
    # Footer
    st.markdown("---")
    st.markdown("""
    <div style='text-align: center; color: gray;'>
        <p>🔌 WCS Skills - MCP Edition | Real Model Context Protocol + LangGraph Orchestration</p>
        <p>Server: mcp_skills_server.py | Client: mcp_skills_client.py | Orchestration: LangGraph</p>
    </div>
    """, unsafe_allow_html=True)


if __name__ == "__main__":
    main()
