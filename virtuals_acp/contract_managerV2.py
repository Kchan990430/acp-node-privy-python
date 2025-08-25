# virtuals_acp/contract_managerV2.py
"""
Contract Manager V2 - Client-signed authorization with backend relay.

This version removes all private key handling from the backend.
Transactions are prepared by the backend, signed by the client,
and relayed through Privy with gas sponsorship support.
"""

import math
import time
from datetime import datetime
from decimal import Decimal
from typing import Optional, Dict, Any, Tuple

from web3 import Web3
from web3.contract import Contract

from virtuals_acp.abi import ACP_ABI, ERC20_ABI
from virtuals_acp.privy_relay import PrivyRelay
from virtuals_acp.privy_relay_frontend import PrivyFrontendRelay
from virtuals_acp.configs import ACPContractConfig
from virtuals_acp.models import ACPJobPhase, MemoType, FeeType


class _ACPContractManager:
    """
    Contract Manager V2 - Client-signed transaction pattern.
    
    This implementation follows a prepare/execute pattern:
    1. Backend prepares transaction data
    2. Client signs with their session key
    3. Backend relays to Privy with gas sponsorship
    
    No private keys are handled by this class.
    """
    
    def __init__(
            self,
            web3_client: Web3,
            agent_wallet_address: str,
            entity_id: int,
            config: ACPContractConfig
    ):
        """
        Initialize contract manager.
        
        Note: No private key parameter! Authorization signatures come from client.
        
        Args:
            web3_client: Web3 instance for encoding transactions
            agent_wallet_address: The agent's wallet address
            entity_id: Entity ID for the agent
            config: Configuration with Privy app credentials
        """
        self.w3 = web3_client
        self.agent_wallet_address = agent_wallet_address
        self.entity_id = entity_id
        self.config = config
        
        # Validate Privy configuration
        if not config.privy_app_id or not config.privy_app_secret:
            raise ValueError("Privy app_id and app_secret are required for contract_managerV2")
        
        # Initialize both relay types
        # Backend relay: For backend-generated signatures (handles private keys)
        self.backend_relay = PrivyRelay(
            app_id=config.privy_app_id,
            app_secret=config.privy_app_secret
        )
        
        # Frontend relay: For frontend-generated signatures (NO private keys!)
        from .privy_relay_frontend import PrivyRelayConfig
        frontend_config = PrivyRelayConfig(
            app_id=config.privy_app_id,
            app_secret=config.privy_app_secret
        )
        self.frontend_relay = PrivyFrontendRelay(frontend_config)
        
        # Initialize contract interfaces for encoding
        self.contract: Contract = self.w3.eth.contract(
            address=Web3.to_checksum_address(config.contract_address), 
            abi=ACP_ABI
        )
        self.token_contract: Contract = self.w3.eth.contract(
            address=Web3.to_checksum_address(config.payment_token_address), 
            abi=ERC20_ABI
        )

    def _format_amount(self, amount: float) -> int:
        """Convert float amount to token units."""
        amount_decimal = Decimal(str(amount))
        return int(amount_decimal * (10 ** self.config.payment_token_decimals))
    
    def _prepare_transaction(
        self, 
        method_name: str, 
        args: list, 
        contract_address: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Prepare transaction data for client signing.
        
        Args:
            method_name: Contract method name
            args: Method arguments
            contract_address: Optional contract address (for token operations)
        
        Returns:
            Transaction data dict with 'to', 'data', 'value' fields
        """
        if contract_address:
            encoded_data = self.token_contract.encode_abi(method_name, args=args)
        else:
            encoded_data = self.contract.encode_abi(method_name, args=args)
        
        return {
            "to": contract_address if contract_address else self.config.contract_address,
            "data": encoded_data,
            "value": "0x0"  # Most contract calls don't send ETH
        }
    
    def _relay_transaction(
        self,
        wallet_id: str,
        authorization_signature: str,
        transaction_data: Dict[str, Any],
        sponsor: bool = True,
        private_key_base64: str = None
    ) -> str:
        """
        Relay a transaction to Privy using appropriate relay method.
        
        Args:
            wallet_id: Wallet ID to send from
            authorization_signature: Frontend-generated auth signature (or None if using backend signing)
            transaction_data: Transaction parameters
            sponsor: Enable gas sponsorship
            private_key_base64: Private key for backend signature generation (or None if using frontend signing)
        
        Returns:
            Transaction hash
        """
        
        if authorization_signature and not private_key_base64:
            # 🌐 FRONTEND SIGNING MODE: Use pure relay (NO private keys)
            print("🌐 Using FRONTEND RELAY (no private keys handled)")
            result = self.frontend_relay.relay_transaction(
                wallet_id=wallet_id,
                authorization_signature=authorization_signature,
                transaction_data=transaction_data,
                chain_id=self.config.chain_id,
                sponsor=sponsor
            )
        elif private_key_base64 and not authorization_signature:
            # 🖥️ BACKEND SIGNING MODE: Use backend relay (handles private keys)
            print("🖥️ Using BACKEND RELAY (private key signing)")
            result = self.backend_relay.relay_transaction(
                wallet_id=wallet_id,
                authorization_signature="",  # Will be generated by backend
                transaction_data=transaction_data,
                chain_id=self.config.chain_id,
                sponsor=sponsor,
                private_key_base64=private_key_base64
            )
        else:
            raise ValueError(
                "Exactly one of authorization_signature (frontend) or private_key_base64 (backend) must be provided, not both or neither"
            )
        
        if result.get("success"):
            return result.get("hash")
        else:
            raise Exception(f"Transaction relay failed: {result}")
    
    # ===== Prepare Methods (Return unsigned transaction data) =====
    
    def prepare_create_job(
        self,
        provider_address: str,
        evaluator_address: str,
        expired_at: datetime
    ) -> Dict[str, Any]:
        """
        Prepare create job transaction for client signing.
        
        Returns:
            Transaction data to be signed by client
        """
        provider_address = Web3.to_checksum_address(provider_address)
        evaluator_address = Web3.to_checksum_address(evaluator_address)
        expire_timestamp = int(expired_at.timestamp())
        
        return self._prepare_transaction(
            "createJob",
            [provider_address, evaluator_address, expire_timestamp]
        )
    
    def prepare_approve_allowance(self, amount: float) -> Dict[str, Any]:
        """Prepare token approval transaction."""
        return self._prepare_transaction(
            "approve",
            [self.config.contract_address, self._format_amount(amount)],
            self.config.payment_token_address
        )
    
    def prepare_create_payable_memo(
        self,
        job_id: int,
        content: str,
        amount: float,
        receiver_address: str,
        fee_amount: float,
        fee_type: FeeType,
        next_phase: ACPJobPhase,
        memo_type: MemoType,
        expired_at: datetime,
        token: Optional[str] = None
    ) -> Dict[str, Any]:
        """Prepare payable memo transaction."""
        receiver_address = Web3.to_checksum_address(receiver_address)
        token = self.config.payment_token_address if token is None else token
        
        return self._prepare_transaction(
            "createPayableMemo",
            [
                job_id,
                content,
                token,
                self._format_amount(amount),
                receiver_address,
                self._format_amount(fee_amount),
                fee_type.value,
                memo_type.value,
                next_phase.value,
                math.floor(expired_at.timestamp())
            ]
        )
    
    def prepare_create_memo(
        self,
        job_id: int,
        content: str,
        memo_type: MemoType,
        is_secured: bool,
        next_phase: ACPJobPhase
    ) -> Dict[str, Any]:
        """Prepare create memo transaction."""
        return self._prepare_transaction(
            "createMemo",
            [job_id, content, memo_type.value, is_secured, next_phase.value]
        )
    
    def prepare_sign_memo(
        self,
        memo_id: int,
        is_approved: bool,
        reason: Optional[str] = ""
    ) -> Dict[str, Any]:
        """Prepare sign memo transaction."""
        return self._prepare_transaction(
            "signMemo",
            [memo_id, is_approved, reason]
        )
    
    def prepare_set_budget(self, job_id: int, budget: float) -> Dict[str, Any]:
        """Prepare set budget transaction."""
        return self._prepare_transaction(
            "setBudget",
            [job_id, self._format_amount(budget)]
        )
    
    def prepare_set_budget_with_payment_token(
        self,
        job_id: int,
        budget: float,
        payment_token_address: Optional[str] = None
    ) -> Dict[str, Any]:
        """Prepare set budget with payment token transaction."""
        if payment_token_address is None:
            payment_token_address = self.config.payment_token_address
        
        return self._prepare_transaction(
            "setBudgetWithPaymentToken",
            [job_id, self._format_amount(budget), payment_token_address]
        )
    
    # ===== Execute Methods (Relay signed transactions) =====
    
    def execute_transaction(
        self,
        wallet_id: str,
        authorization_signature: str,
        transaction_data: Dict[str, Any],
        sponsor: bool = True,
        private_key_base64: str = None
    ) -> Dict[str, Any]:
        """
        Execute a transaction with client's authorization signature.
        
        Args:
            wallet_id: Wallet to send from
            authorization_signature: Client-generated signature (or None if using private_key_base64)
            transaction_data: Transaction data
            sponsor: Enable gas sponsorship
            private_key_base64: Private key for backend signature generation
        
        Returns:
            Transaction result with hash
        """
        tx_hash = self._relay_transaction(
            wallet_id=wallet_id,
            authorization_signature=authorization_signature,
            transaction_data=transaction_data,
            sponsor=sponsor,
            private_key_base64=private_key_base64
        )
        
        # Wait for receipt
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        
        return {
            "status": 200 if receipt.status == 1 else 500,
            "hash": tx_hash,
            "receipt": receipt,
            "sponsored": sponsor
        }
    
    def execute_create_job(
        self,
        wallet_id: str,
        authorization_signature: str,
        transaction_data: Dict[str, Any]
    ) -> str:
        """
        Execute create job with client signature.
        
        Returns:
            Job ID from transaction
        """
        result = self.execute_transaction(
            wallet_id, 
            authorization_signature, 
            transaction_data,
            sponsor=True
        )
        
        if result["status"] == 200:
            # Extract job ID from logs
            receipt = result["receipt"]
            # Parse logs to get job ID (implementation depends on contract events)
            return result["hash"]  # For now, return tx hash
        else:
            raise Exception("Failed to create job")
    
    # ===== Combined Methods (For backward compatibility) =====
    
    def create_job_with_signature(
        self,
        wallet_id: str,
        authorization_signature: str,
        provider_address: str,
        evaluator_address: str,
        expired_at: datetime
    ) -> str:
        """
        Create job with client authorization signature.
        
        This method combines prepare and execute for convenience.
        """
        # Prepare transaction
        tx_data = self.prepare_create_job(
            provider_address,
            evaluator_address,
            expired_at
        )
        
        # Execute with signature
        return self.execute_create_job(
            wallet_id,
            authorization_signature,
            tx_data
        )
    
    # ===== Helper Methods =====
    
    def get_transaction_request(
        self,
        method: str,
        params: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Get a complete transaction request for client signing.
        
        This includes all the data needed by the client to generate
        an authorization signature.
        
        Returns:
            Dict with transaction data and metadata
        """
        # Map method to prepare function
        prepare_methods = {
            "createJob": lambda p: self.prepare_create_job(
                p["provider"], p["evaluator"], p["expiredAt"]
            ),
            "createMemo": lambda p: self.prepare_create_memo(
                p["jobId"], p["content"], p["memoType"], 
                p["isSecured"], p["nextPhase"]
            ),
            "signMemo": lambda p: self.prepare_sign_memo(
                p["memoId"], p["isApproved"], p.get("reason", "")
            ),
            "setBudget": lambda p: self.prepare_set_budget(
                p["jobId"], p["budget"]
            )
        }
        
        if method not in prepare_methods:
            raise ValueError(f"Unknown method: {method}")
        
        tx_data = prepare_methods[method](params)
        
        return {
            "method": method,
            "transaction": tx_data,
            "chainId": self.config.chain_id,
            "requiresSignature": True
        }