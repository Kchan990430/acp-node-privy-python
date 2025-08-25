#!/usr/bin/env python3
"""
API Server for ACP Python SDK
Exposes the Python SDK functionality as REST API for frontend integration.
"""

import os
from datetime import datetime
from typing import Dict, Any, Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from web3 import Web3
import requests

from virtuals_acp.contract_managerV2 import ACPContractManagerV2
from virtuals_acp.configs import BASE_SEPOLIA_CONFIG, BASE_MAINNET_CONFIG
from virtuals_acp.models import ACPJobPhase, MemoType, FeeType
from virtuals_acp.websocket_events import WebSocketManager, ACPEventListener, EventType


# ===== Request/Response Models =====

class PrepareJobRequest(BaseModel):
    provider_address: str
    evaluator_address: str
    expired_at: str  # ISO format datetime
    wallet_id: str


class ExecuteTransactionRequest(BaseModel):
    wallet_id: str
    authorization_signature: Optional[str] = None  # Temporarily optional for backward compatibility
    transaction_data: Dict[str, Any]
    sponsor: bool = True


class CreateMemoRequest(BaseModel):
    job_id: int
    content: str
    memo_type: int
    is_secured: bool
    next_phase: int


class CreatePayableMemoRequest(BaseModel):
    job_id: int
    content: str
    amount: float
    receiver_address: str
    fee_amount: float
    fee_type: int
    next_phase: int
    memo_type: int
    expired_at: str
    token: Optional[str] = None


class SignMemoRequest(BaseModel):
    memo_id: int
    is_approved: bool
    reason: Optional[str] = ""


class SetBudgetRequest(BaseModel):
    job_id: int
    budget: float


class SetBudgetWithTokenRequest(BaseModel):
    job_id: int
    budget: float
    payment_token_address: Optional[str] = None


class ApproveAllowanceRequest(BaseModel):
    amount: float


# ===== App Configuration =====

# Load configuration from environment
config = BASE_SEPOLIA_CONFIG if os.getenv("CHAIN_ENV", "base-sepolia") == "base-sepolia" else BASE_MAINNET_CONFIG

# Override with environment variables if provided
config.privy_app_id = os.getenv("PRIVY_APP_ID", config.privy_app_id)
config.privy_app_secret = os.getenv("PRIVY_APP_SECRET", config.privy_app_secret)
config.privy_wallet_id = os.getenv("PRIVY_WALLET_ID", config.privy_wallet_id)

# Validate configuration
if not config.privy_app_id or not config.privy_app_secret:
    raise ValueError("PRIVY_APP_ID and PRIVY_APP_SECRET must be set")


# ===== Application Setup =====

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    global event_listener, ws_manager
    
    # Startup
    print(f"🚀 Starting ACP API Server")
    print(f"   Chain: {config.chain_env}")
    print(f"   RPC: {config.rpc_url}")
    print(f"   Contract: {config.contract_address}")
    
    # Initialize event listener and WebSocket manager
    event_listener = ACPEventListener(w3, manager.contract, poll_interval=2.0)
    ws_manager = WebSocketManager(event_listener)
    
    # Start event listener
    await event_listener.start()
    print("✅ Event listener started")
    
    yield
    
    # Shutdown
    if event_listener:
        await event_listener.stop()
        print("👋 Event listener stopped")
    print("👋 Shutting down ACP API Server")


app = FastAPI(
    title="ACP Python SDK API",
    description="REST API for ACP Python SDK with client-signed authorization",
    version="2.0.0",
    lifespan=lifespan
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Web3 and Contract Manager
w3 = Web3(Web3.HTTPProvider(config.rpc_url))
manager = ACPContractManagerV2(
    web3_client=w3,
    agent_wallet_address="0x0000000000000000000000000000000000000000",  # Will be overridden per request
    entity_id=1,  # Will be overridden per request
    config=config,
    wallet_id=os.getenv("PRIVY_WALLET_ID"),
    authorization_signature=os.getenv("PRIVY_AUTH_SIGNATURE")  # Frontend-generated only
)


# ===== Health Check =====

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "chain": config.chain_env,
        "chain_id": config.chain_id,
        "contract": config.contract_address
    }


# ===== Prepare Endpoints (Return unsigned transaction data) =====

@app.post("/api/prepare/create-job")
async def prepare_create_job(request: PrepareJobRequest):
    """
    Prepare create job transaction for client signing.
    
    Returns transaction data AND the exact RPC payload to sign.
    """
    try:
        expired_at = datetime.fromisoformat(request.expired_at.replace('Z', '+00:00'))
        
        # Use _prepare_transaction directly since prepare_* methods were removed
        from web3 import Web3 as W3
        provider_addr = W3.to_checksum_address(request.provider_address)
        evaluator_addr = W3.to_checksum_address(request.evaluator_address)
        expire_timestamp = int(expired_at.timestamp())
        
        tx_data = manager._prepare_transaction(
            "createJob",
            [provider_addr, evaluator_addr, expire_timestamp]
        )
        
        # IMPORTANT: Create the exact RPC payload that will be sent to Privy
        # Frontend must sign THIS exact JSON structure
        rpc_payload = {
            "method": "eth_sendTransaction",
            "caip2": f"eip155:{config.chain_id}",
            "chain_type": "ethereum",
            "sponsor": True,
            "params": {
                "transaction": tx_data
            }
        }
        
        # Create signature message (what frontend should sign)
        import json
        import hashlib
        # Use same JSON formatting as privy_relay.py
        signature_message = json.dumps(rpc_payload, separators=(',', ':'), sort_keys=True)
        
        # Also provide the hash for debugging
        message_hash = hashlib.sha256(signature_message.encode()).hexdigest()
        
        return {
            "success": True,
            "transaction": tx_data,
            "wallet_id": request.wallet_id,
            "requires_signature": True,
            "chain_id": config.chain_id,
            "rpc_payload": rpc_payload,  # The exact payload to sign
            "signature_message": signature_message,  # The exact string to sign
            "message_hash": message_hash,  # For debugging
            "signing_instructions": {
                "step1": "This exact message must be signed",
                "step2": "Use keccak256 to hash the message",
                "step3": "Sign the hash with your session private key",
                "step4": "The signer address must be registered on the wallet"
            }
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/prepare/create-memo")
async def prepare_create_memo(request: CreateMemoRequest):
    """Prepare create memo transaction."""
    try:
        tx_data = manager._prepare_transaction(
            "createMemo",
            [request.job_id, request.content, request.memo_type, request.is_secured, request.next_phase]
        )
        
        return {
            "success": True,
            "transaction": tx_data,
            "requires_signature": True,
            "chain_id": config.chain_id
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/prepare/sign-memo")
async def prepare_sign_memo(request: SignMemoRequest):
    """Prepare sign memo transaction."""
    try:
        tx_data = manager._prepare_transaction(
            "signMemo",
            [request.memo_id, request.is_approved, request.reason or ""]
        )
        
        return {
            "success": True,
            "transaction": tx_data,
            "requires_signature": True,
            "chain_id": config.chain_id
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/prepare/set-budget")
async def prepare_set_budget(request: SetBudgetRequest):
    """Prepare set budget transaction."""
    try:
        tx_data = manager._prepare_transaction(
            "setBudget",
            [request.job_id, manager._format_amount(request.budget)]
        )
        
        return {
            "success": True,
            "transaction": tx_data,
            "requires_signature": True,
            "chain_id": config.chain_id
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/prepare/set-budget-with-token")
async def prepare_set_budget_with_token(request: SetBudgetWithTokenRequest):
    """Prepare set budget with payment token transaction."""
    try:
        payment_token = request.payment_token_address or config.payment_token_address
        tx_data = manager._prepare_transaction(
            "setBudgetWithPaymentToken",
            [request.job_id, manager._format_amount(request.budget), payment_token]
        )
        
        return {
            "success": True,
            "transaction": tx_data,
            "requires_signature": True,
            "chain_id": config.chain_id
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/prepare/approve-allowance")
async def prepare_approve_allowance(request: ApproveAllowanceRequest):
    """Prepare token approval transaction."""
    try:
        tx_data = manager._prepare_transaction(
            "approve",
            [config.contract_address, manager._format_amount(request.amount)],
            config.payment_token_address
        )
        
        return {
            "success": True,
            "transaction": tx_data,
            "requires_signature": True,
            "chain_id": config.chain_id
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/prepare/create-payable-memo")
async def prepare_create_payable_memo(request: CreatePayableMemoRequest):
    """Prepare create payable memo transaction."""
    try:
        expired_at = datetime.fromisoformat(request.expired_at.replace('Z', '+00:00'))
        
        import math
        from web3 import Web3 as W3
        receiver_addr = W3.to_checksum_address(request.receiver_address)
        token = request.token or config.payment_token_address
        
        tx_data = manager._prepare_transaction(
            "createPayableMemo",
            [
                request.job_id,
                request.content,
                token,
                manager._format_amount(request.amount),
                receiver_addr,
                manager._format_amount(request.fee_amount),
                request.fee_type,
                request.memo_type,
                request.next_phase,
                math.floor(expired_at.timestamp())
            ]
        )
        
        return {
            "success": True,
            "transaction": tx_data,
            "requires_signature": True,
            "chain_id": config.chain_id
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ===== Execute Endpoints (Relay signed transactions) =====

@app.post("/api/execute/transaction")
async def execute_transaction(request: ExecuteTransactionRequest):
    """
    Execute a transaction with client's authorization signature.
    
    This is the generic execution endpoint that can handle any transaction.
    """
    try:
        # Check if authorization signature is provided
        if not request.authorization_signature:
            # Provide helpful error message for frontend migration
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "authorization_signature is required",
                    "message": "Frontend must generate and provide an authorization signature for all transactions. Backend signing has been removed for security.",
                    "required_fields": ["wallet_id", "authorization_signature", "transaction_data"],
                    "migration_guide": "See FRONTEND_CHANGES_REQUIRED.md for details"
                }
            )
        
        result = manager.execute_transaction(
            wallet_id=request.wallet_id,
            authorization_signature=request.authorization_signature,
            transaction_data=request.transaction_data,
            sponsor=request.sponsor
        )
        
        return {
            "success": True,
            "hash": result["hash"],
            "status": result["status"],
            "sponsored": result.get("sponsored", False)
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/execute/create-job")
async def execute_create_job(request: ExecuteTransactionRequest):
    """Execute create job with client signature."""
    try:
        # execute_create_job was removed, use execute_transaction directly
        result = manager.execute_transaction(
            wallet_id=request.wallet_id,
            authorization_signature=request.authorization_signature,
            transaction_data=request.transaction_data,
            sponsor=True
        )
        tx_hash = result["hash"] if result["status"] == 200 else None
        if not tx_hash:
            raise Exception("Failed to create job")
        
        return {
            "success": True,
            "hash": tx_hash,
            "job_id": None  # TODO: Extract from logs
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ===== Combined Endpoints (Prepare + Execute) =====

class CreateJobRequest(BaseModel):
    provider_address: str
    evaluator_address: str
    expired_at: str


@app.post("/api/create-job")
async def create_job(request: CreateJobRequest):
    """
    Create job with client authorization signature.
    
    This endpoint combines prepare and execute for convenience.
    The client must have already generated the authorization signature
    for the exact transaction data.
    """
    try:
        expired_at = datetime.fromisoformat(request.expired_at.replace('Z', '+00:00'))
        
        # create_job_with_signature was removed, use the base interface method
        tx_hash = manager.create_job(
            provider_address=request.provider_address,
            evaluator_address=request.evaluator_address,
            expired_at=expired_at
        )
        
        return {
            "success": True,
            "hash": tx_hash
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ===== Imports for WebSocket =====

import uuid

# These will be initialized in lifespan
event_listener = None
ws_manager = None


@app.websocket("/ws/{wallet_id}")
async def websocket_endpoint(websocket: WebSocket, wallet_id: str):
    """
    WebSocket endpoint for real-time events.
    
    Clients can connect to receive events like:
    - New jobs and job updates
    - Memo creation and signing
    - Budget changes
    - Payment and delivery notifications
    - Evaluation requests and completions
    - Transaction confirmations
    """
    connection_id = str(uuid.uuid4())
    
    try:
        await ws_manager.connect(connection_id, websocket, wallet_id)
        
        while True:
            # Handle incoming messages
            data = await websocket.receive_text()
            await ws_manager.handle_message(connection_id, data)
            
    except WebSocketDisconnect:
        ws_manager.disconnect(connection_id)
    except Exception as e:
        print(f"WebSocket error: {e}")
        ws_manager.disconnect(connection_id)


# Event handlers are now in the lifespan context manager


# ===== Read-Only Endpoints =====

@app.get("/api/jobs/{job_id}")
async def get_job(job_id: int):
    """Get job details by ID."""
    try:
        # This would call the contract to get job details
        # For now, return a placeholder
        return {
            "success": True,
            "job": {
                "id": job_id,
                "status": "pending"
            }
        }
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Job not found: {str(e)}")


@app.get("/api/memos/{memo_id}")
async def get_memo(memo_id: int):
    """Get memo details by ID."""
    try:
        # This would call the contract to get memo details
        return {
            "success": True,
            "memo": {
                "id": memo_id,
                "status": "pending"
            }
        }
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Memo not found: {str(e)}")


@app.get("/api/agents")
async def browse_agents(
    keyword: Optional[str] = None,
    cluster: Optional[str] = None,
    sort_by: Optional[str] = None,
    limit: int = 10
):
    """Browse available agents."""
    try:
        # This would call the agent registry
        # For now, return placeholder data
        return {
            "success": True,
            "agents": [],
            "total": 0
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ===== Utility Endpoints =====

@app.get("/api/config")
async def get_config():
    """Get current configuration (public info only)."""
    return {
        "chain": config.chain_env,
        "chain_id": config.chain_id,
        "contract_address": config.contract_address,
        "payment_token_address": config.payment_token_address,
        "rpc_url": config.rpc_url,
        "privy_app_id_configured": bool(config.privy_app_id),
        "privy_app_id_length": len(config.privy_app_id) if config.privy_app_id else 0
    }


@app.get("/api/test-wallet/{wallet_id}")
async def test_wallet(wallet_id: str):
    """Test if a wallet exists in Privy."""
    try:
        import base64
        auth_string = base64.b64encode(f"{config.privy_app_id}:{config.privy_app_secret}".encode()).decode()
        
        # Try to get wallet info
        response = requests.get(
            f"https://api.privy.io/v1/wallets/{wallet_id}",
            headers={
                "Authorization": f"Basic {auth_string}",
                "privy-app-id": config.privy_app_id
            }
        )
        
        if response.status_code == 200:
            wallet_data = response.json()
            return {
                "success": True,
                "wallet_exists": True,
                "wallet_id": wallet_id,
                "wallet_info": {
                    "address": wallet_data.get("address"),
                    "chain_type": wallet_data.get("chain_type"),
                    "wallet_type": wallet_data.get("wallet_type"),
                    "has_signers": bool(wallet_data.get("signers", []))
                }
            }
        elif response.status_code == 404:
            return {
                "success": False,
                "wallet_exists": False,
                "message": f"Wallet {wallet_id} not found"
            }
        else:
            return {
                "success": False,
                "message": f"Error checking wallet: {response.status_code}",
                "error": response.text
            }
    except Exception as e:
        return {
            "success": False,
            "message": f"Error: {str(e)}"
        }


@app.get("/api/test-privy")
async def test_privy():
    """Test Privy connection (for debugging)."""
    try:
        # Test if credentials are valid by making a simple API call
        import base64
        auth_string = base64.b64encode(f"{config.privy_app_id}:{config.privy_app_secret}".encode()).decode()
        
        # Test with a simple endpoint that doesn't require wallet ID
        response = requests.post(
            "https://api.privy.io/v1/wallets",
            headers={
                "Authorization": f"Basic {auth_string}",
                "privy-app-id": config.privy_app_id,
                "Content-Type": "application/json"
            },
            json={}  # Empty body for test
        )
        
        if response.status_code == 200:
            return {
                "success": True,
                "message": "Privy credentials are valid",
                "app_id": config.privy_app_id[:10] + "..." if config.privy_app_id else None
            }
        else:
            return {
                "success": False,
                "message": f"Privy API error: {response.status_code}",
                "error": response.text
            }
    except Exception as e:
        return {
            "success": False,
            "message": f"Error testing Privy: {str(e)}"
        }


class ValidateSignatureRequest(BaseModel):
    signature: str
    message: str
    wallet_id: str

class VerifyPrivateKeyRequest(BaseModel):
    private_key: str

@app.post("/api/verify-private-key")
async def verify_private_key(request: VerifyPrivateKeyRequest):
    """
    Verify what address a private key corresponds to.
    This helps debug session signer setup.
    """
    try:
        from eth_account import Account
        
        # Format private key
        private_key = request.private_key
        if not private_key.startswith('0x'):
            private_key = '0x' + private_key
            
        # Get the address
        account = Account.from_key(private_key)
        address = account.address
        
        return {
            "success": True,
            "private_key_preview": request.private_key[:20] + "...",
            "address": address,
            "wallet_id": "ulkh8i0f6hkg2uu9ns1dt267",
            "next_steps": [
                f"Register {address} as a session signer on wallet ulkh8i0f6hkg2uu9ns1dt267",
                "Use this private key in the frontend modal",
                "The signature should then be accepted by Privy"
            ]
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "help": "Make sure private key is 64 hex characters"
        }

@app.post("/api/validate-signature")
async def validate_signature(request: ValidateSignatureRequest):
    """
    Validate an authorization signature (helper endpoint).
    
    This helps debug signature generation by verifying the signature matches the message.
    """
    import hashlib
    import json
    
    try:
        # Verify signature format
        is_hex = request.signature.startswith('0x')
        sig_length = len(request.signature) - 2 if is_hex else len(request.signature)
        
        # Should be 65 bytes (130 hex chars)
        valid_length = sig_length == 130
        
        # Hash the message to compare
        message_hash = hashlib.sha256(request.message.encode()).hexdigest()
        
        # Parse the message to check structure
        try:
            parsed = json.loads(request.message)
            has_method = "method" in parsed
            has_caip2 = "caip2" in parsed
            has_params = "params" in parsed
            valid_structure = has_method and has_caip2 and has_params
        except:
            valid_structure = False
        
        return {
            "valid_format": is_hex and valid_length,
            "signature_length": sig_length,
            "expected_length": 130,
            "message_hash": message_hash,
            "valid_json_structure": valid_structure,
            "wallet_id": request.wallet_id,
            "debug_info": {
                "signature_preview": request.signature[:20] + "...",
                "message_preview": request.message[:100] + "..."
            }
        }
    except Exception as e:
        return {
            "error": str(e),
            "valid_format": False
        }


# ===== Main =====

if __name__ == "__main__":
    import uvicorn
    
    port = int(os.getenv("PORT", "8000"))
    host = os.getenv("HOST", "0.0.0.0")
    
    print(f"Starting server on {host}:{port}")
    
    uvicorn.run(
        "api_server:app",  # Use string import for reload to work
        host=host,
        port=port,
        reload=True,  # Enable auto-reload for development
        log_level="info"
    )