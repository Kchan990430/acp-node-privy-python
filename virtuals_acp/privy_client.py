# virtuals_acp/privy_client.py

import json
import time
from typing import Dict, Any, Optional
from dataclasses import dataclass

import requests
from web3 import Web3
from eth_account import Account
from eth_utils import to_hex


@dataclass
class PrivyConfig:
    """Configuration for Privy client"""
    app_id: str
    app_secret: str
    base_url: str = "https://auth.privy.io"


class PrivyWalletAPI:
    """Python implementation of Privy Wallet API for server-side usage"""
    
    def __init__(self, config: PrivyConfig):
        self.config = config
        self.session = requests.Session()
        self.session.headers.update({
            "Content-Type": "application/json",
            "privy-app-id": config.app_id,
            "Authorization": f"Bearer {config.app_secret}"
        })
        self.authorization_key: Optional[str] = None
    
    def update_authorization_key(self, private_key: str) -> None:
        """Update the authorization key for signing transactions"""
        self.authorization_key = private_key
        # Update session headers with authorization key
        if self.authorization_key:
            self.session.headers.update({
                "Authorization-Key": self.authorization_key
            })
    
    def send_transaction(self, 
                         wallet_id: str,
                         caip2: str,
                         transaction: Dict[str, Any]) -> Dict[str, Any]:
        """
        Send a transaction using Privy Wallet API
        
        Args:
            wallet_id: The Privy wallet ID
            caip2: Chain identifier (e.g., "eip155:84532" for Base Sepolia)
            transaction: Transaction parameters (to, from, data, value, etc.)
        
        Returns:
            Transaction hash and response data
        """
        if not self.authorization_key:
            raise ValueError("Authorization key not set. Call update_authorization_key first.")
        
        endpoint = f"{self.config.base_url}/api/v1/wallets/{wallet_id}/ethereum/send-transaction"
        
        # Format transaction for Privy API
        formatted_tx = {
            "caip2": caip2,
            "transaction": {
                "from": transaction.get("from"),
                "to": transaction.get("to"),
                "data": transaction.get("data", "0x"),
                "value": transaction.get("value"),
                "gasLimit": transaction.get("gasLimit"),
                "maxFeePerGas": transaction.get("maxFeePerGas"),
                "maxPriorityFeePerGas": transaction.get("maxPriorityFeePerGas")
            },
            "sponsor": true
        }
        
        # Remove None values
        formatted_tx["transaction"] = {k: v for k, v in formatted_tx["transaction"].items() if v is not None}
        
        try:
            response = self.session.post(endpoint, json=formatted_tx)
            response.raise_for_status()
            result = response.json()
            
            # Extract transaction hash from response
            tx_hash = result.get("hash") or result.get("transactionHash")
            if not tx_hash:
                raise ValueError("Transaction hash not found in response")
            
            return {"hash": tx_hash, **result}
            
        except requests.exceptions.RequestException as e:
            error_msg = f"Failed to send transaction: {str(e)}"
            if hasattr(e, 'response') and e.response is not None:
                try:
                    error_data = e.response.json()
                    error_msg = f"Privy API error: {error_data.get('message', str(e))}"
                except:
                    error_msg = f"Privy API error: {e.response.text}"
            raise Exception(error_msg)
    
    def create_wallet(self, user_id: str) -> Dict[str, Any]:
        """
        Create a new wallet for a user
        
        Args:
            user_id: The user ID to create wallet for
        
        Returns:
            Wallet information including wallet_id and address
        """
        endpoint = f"{self.config.base_url}/api/v1/users/{user_id}/wallets"
        
        try:
            response = self.session.post(endpoint, json={})
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            error_msg = f"Failed to create wallet: {str(e)}"
            if hasattr(e, 'response') and e.response is not None:
                try:
                    error_data = e.response.json()
                    error_msg = f"Privy API error: {error_data.get('message', str(e))}"
                except:
                    error_msg = f"Privy API error: {e.response.text}"
            raise Exception(error_msg)
    
    def get_wallet(self, wallet_id: str) -> Dict[str, Any]:
        """
        Get wallet information
        
        Args:
            wallet_id: The wallet ID to query
        
        Returns:
            Wallet information
        """
        endpoint = f"{self.config.base_url}/api/v1/wallets/{wallet_id}"
        
        try:
            response = self.session.get(endpoint)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            error_msg = f"Failed to get wallet: {str(e)}"
            if hasattr(e, 'response') and e.response is not None:
                try:
                    error_data = e.response.json()
                    error_msg = f"Privy API error: {error_data.get('message', str(e))}"
                except:
                    error_msg = f"Privy API error: {e.response.text}"
            raise Exception(error_msg)


class PrivyClient:
    """Main Privy client for Python"""
    
    def __init__(self, app_id: str, app_secret: str):
        self.config = PrivyConfig(app_id=app_id, app_secret=app_secret)
        self.wallet_api = PrivyWalletAPI(self.config)
    
    def set_authorization_key(self, private_key: str) -> None:
        """Set the authorization key for wallet operations"""
        self.wallet_api.update_authorization_key(private_key)