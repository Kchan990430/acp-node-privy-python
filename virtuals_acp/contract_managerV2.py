# virtuals_acp/contract_managerV2.py
"""
Contract Manager V2 - Frontend-signed authorization only.

This version requires frontend-generated authorization signatures.
No private keys are handled by the backend - all signing happens on the frontend.
Transactions are prepared by the backend and relayed through Privy with gas sponsorship.
"""

import math
import time
from datetime import datetime
from decimal import Decimal
from typing import Optional, Dict, Any, Tuple

from web3 import Web3
from web3.contract import Contract

from virtuals_acp.abi import ACP_ABI, ERC20_ABI
from virtuals_acp.privy_relay import PrivyFrontendRelay
from virtuals_acp.base_contract_manager import BaseACPContractManager
from virtuals_acp.configs import ACPContractConfig
from virtuals_acp.models import ACPJobPhase, MemoType, FeeType


class ACPContractManagerV2(BaseACPContractManager):
    """
    Contract Manager V2 - Frontend-only authorization signatures.
    
    This implementation REQUIRES frontend-generated authorization signatures:
    1. Backend prepares transaction data
    2. Frontend signs with private key to create authorization signature
    3. Backend relays signature to Privy with gas sponsorship
    
    No private keys are EVER handled by the backend.
    Frontend MUST provide valid authorization signatures.
    """
    
    def __init__(
            self,
            web3_client: Web3,
            agent_wallet_address: str,
            entity_id: int,
            config: ACPContractConfig,
            wallet_id: Optional[str] = None,
            authorization_signature: Optional[str] = None
    ):
        """
        Initialize contract manager with frontend-only signing.
        
        Args:
            web3_client: Web3 instance for encoding transactions
            agent_wallet_address: The agent's wallet address
            entity_id: Entity ID for the agent
            config: Configuration with Privy app credentials
            wallet_id: Privy wallet ID
            authorization_signature: Frontend-generated auth signature (required for transactions)
        """
        super().__init__(web3_client, agent_wallet_address, entity_id, config)
        
        # Store signing credentials
        self.wallet_id = wallet_id
        self.authorization_signature = authorization_signature
        
        # Validate Privy configuration
        if not config.privy_app_id or not config.privy_app_secret:
            raise ValueError("Privy app_id and app_secret are required for contract_managerV2")
        
        # Initialize frontend relay only (NO backend signing!)
        from .privy_relay import PrivyRelayConfig
        relay_config = PrivyRelayConfig(
            app_id=config.privy_app_id,
            app_secret=config.privy_app_secret
        )
        self.relay = PrivyFrontendRelay(relay_config)
        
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
        sponsor: bool = True
    ) -> str:
        """
        Relay a transaction to Privy with frontend-generated authorization.
        
        Args:
            wallet_id: Wallet ID to send from
            authorization_signature: Frontend-generated auth signature (required)
            transaction_data: Transaction parameters
            sponsor: Enable gas sponsorship
        
        Returns:
            Transaction hash
        """
        
        if not authorization_signature:
            raise ValueError(
                "Authorization signature is required. Must be generated on the frontend."
            )
        
        # Use frontend relay only
        result = self.relay.relay_transaction(
            wallet_id=wallet_id,
            authorization_signature=authorization_signature,
            transaction_data=transaction_data,
            chain_id=self.config.chain_id,
            sponsor=sponsor
        )
        
        if result.get("success"):
            return result.get("hash")
        else:
            raise Exception(f"Transaction relay failed: {result}")
    
    # ===== Main Interface Methods (Implementing BaseACPContractManager) =====
    
    def create_job(
        self,
        provider_address: str,
        evaluator_address: str,
        expired_at: datetime
    ) -> str:
        """Create a new job on the blockchain."""
        provider_address = Web3.to_checksum_address(provider_address)
        evaluator_address = Web3.to_checksum_address(evaluator_address)
        expire_timestamp = int(expired_at.timestamp())
        
        tx_data = self._prepare_transaction(
            "createJob",
            [provider_address, evaluator_address, expire_timestamp]
        )
        
        tx_hash = self._relay_transaction(
            wallet_id=self.wallet_id,
            authorization_signature=self.authorization_signature,
            transaction_data=tx_data,
            sponsor=True
        )
        
        return tx_hash
    
    def approve_allowance(self, amount: float) -> Dict[str, Any]:
        """Approve token allowance for the contract."""
        tx_data = self._prepare_transaction(
            "approve",
            [self.config.contract_address, self._format_amount(amount)],
            self.config.payment_token_address
        )
        
        tx_hash = self._relay_transaction(
            wallet_id=self.wallet_id,
            authorization_signature=self.authorization_signature,
            transaction_data=tx_data,
            sponsor=True
        )
        
        # Wait for receipt to return consistent format
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        return {
            "status": 200 if receipt.status == 1 else 500,
            "hash": tx_hash,
            "receipt": receipt
        }
    
    def create_payable_memo(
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
        """Create a payable memo for a job."""
        receiver_address = Web3.to_checksum_address(receiver_address)
        token = self.config.payment_token_address if token is None else token
        
        tx_data = self._prepare_transaction(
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
        
        tx_hash = self._relay_transaction(
            wallet_id=self.wallet_id,
            authorization_signature=self.authorization_signature,
            transaction_data=tx_data,
            sponsor=True
        )
        
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        return {
            "status": 200 if receipt.status == 1 else 500,
            "hash": tx_hash,
            "receipt": receipt
        }
    
    def create_memo(
        self,
        job_id: int,
        content: str,
        memo_type: MemoType,
        is_secured: bool,
        next_phase: ACPJobPhase
    ) -> Dict[str, Any]:
        """Create a memo for a job."""
        tx_data = self._prepare_transaction(
            "createMemo",
            [job_id, content, memo_type.value, is_secured, next_phase.value]
        )
        
        tx_hash = self._relay_transaction(
            wallet_id=self.wallet_id,
            authorization_signature=self.authorization_signature,
            transaction_data=tx_data,
            sponsor=True
        )
        
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        return {
            "status": 200 if receipt.status == 1 else 500,
            "hash": tx_hash,
            "receipt": receipt
        }
    
    def sign_memo(
        self,
        memo_id: int,
        is_approved: bool,
        reason: Optional[str] = ""
    ) -> Dict[str, Any]:
        """Sign a memo (approve or reject)."""
        tx_data = self._prepare_transaction(
            "signMemo",
            [memo_id, is_approved, reason]
        )
        
        tx_hash = self._relay_transaction(
            wallet_id=self.wallet_id,
            authorization_signature=self.authorization_signature,
            transaction_data=tx_data,
            sponsor=True
        )
        
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        return {
            "status": 200 if receipt.status == 1 else 500,
            "hash": tx_hash,
            "receipt": receipt
        }
    
    def set_budget(self, job_id: int, budget: float) -> Dict[str, Any]:
        """Set budget for a job."""
        tx_data = self._prepare_transaction(
            "setBudget",
            [job_id, self._format_amount(budget)]
        )
        
        tx_hash = self._relay_transaction(
            wallet_id=self.wallet_id,
            authorization_signature=self.authorization_signature,
            transaction_data=tx_data,
            sponsor=True
        )
        
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        return {
            "status": 200 if receipt.status == 1 else 500,
            "hash": tx_hash,
            "receipt": receipt
        }
    
    def set_budget_with_payment_token(
        self,
        job_id: int,
        budget: float,
        payment_token_address: str = None
    ) -> Dict[str, Any]:
        """Set budget with specific payment token."""
        if payment_token_address is None:
            payment_token_address = self.config.payment_token_address
        
        tx_data = self._prepare_transaction(
            "setBudgetWithPaymentToken",
            [job_id, self._format_amount(budget), payment_token_address]
        )
        
        tx_hash = self._relay_transaction(
            wallet_id=self.wallet_id,
            authorization_signature=self.authorization_signature,
            transaction_data=tx_data,
            sponsor=True
        )
        
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        return {
            "status": 200 if receipt.status == 1 else 500,
            "hash": tx_hash,
            "receipt": receipt
        }
    
    def validate_transaction(self, hash_value: str) -> Dict[str, Any]:
        """Validate a transaction by its hash."""
        try:
            receipt = self.w3.eth.wait_for_transaction_receipt(hash_value)
            return {
                "status": 200 if receipt.status == 1 else 500,
                "hash": hash_value,
                "receipt": receipt
            }
        except Exception as e:
            raise Exception(f"Failed to validate transaction {hash_value}: {e}")
    
    # ===== V2-Specific Helper Method for API Server =====
    # NOTE: This method is NOT part of the base interface and is specific to V2 (Privy)
    
    def execute_transaction(
        self,
        wallet_id: str,
        authorization_signature: str,
        transaction_data: Dict[str, Any],
        sponsor: bool = True
    ) -> Dict[str, Any]:
        """
        Execute a transaction with frontend authorization signature.
        
        NOTE: This is a V2-specific helper method for the API server to execute arbitrary transactions.
        It is NOT part of the BaseACPContractManager interface and is not available in V1 (Alchemy).
        
        Args:
            wallet_id: Wallet to send from
            authorization_signature: Frontend-generated signature (required)
            transaction_data: Transaction data from prepare endpoints
            sponsor: Enable gas sponsorship
        
        Returns:
            Transaction result with hash
        """
        tx_hash = self._relay_transaction(
            wallet_id=wallet_id,
            authorization_signature=authorization_signature,
            transaction_data=transaction_data,
            sponsor=sponsor
        )
        
        # Wait for receipt
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        
        return {
            "status": 200 if receipt.status == 1 else 500,
            "hash": tx_hash,
            "receipt": receipt,
            "sponsored": sponsor
        }
    
    
