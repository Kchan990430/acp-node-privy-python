# virtuals_acp/privy_relay_frontend.py
"""
Pure frontend signature relay for Privy API.
This module NEVER handles private keys - only relays pre-signed authorization signatures.
"""

import requests
from typing import Dict, Any
from dataclasses import dataclass
import json


@dataclass
class PrivyRelayConfig:
    """Configuration for Privy relay"""
    app_id: str
    app_secret: str
    api_url: str = "https://api.privy.io"


class PrivyFrontendRelay:
    """
    Pure relay service for frontend-generated authorization signatures.
    
    🔒 SECURITY GUARANTEE: This class NEVER handles private keys.
    🌐 PURPOSE: Relay pre-signed authorization signatures to Privy API.
    """
    
    def __init__(self, config: PrivyRelayConfig):
        self.config = config
        self.app_id = config.app_id
        self.app_secret = config.app_secret
        self.api_url = config.api_url
        
        # Create session with basic auth
        self.session = requests.Session()
        basic_auth = f"{self.app_id}:{self.app_secret}"
        import base64
        auth_header = base64.b64encode(basic_auth.encode()).decode()
        
        self.session.headers.update({
            "Authorization": f"Basic {auth_header}",
            "Content-Type": "application/json",
            "privy-app-id": self.app_id
        })
    
    def relay_transaction(
        self,
        wallet_id: str,
        authorization_signature: str,  # 🌐 Pre-signed by frontend
        transaction_data: Dict[str, Any],
        chain_id: int = 84532,
        sponsor: bool = True
    ) -> Dict[str, Any]:
        """
        Relay a frontend-signed transaction to Privy.
        
        🔒 SECURITY: NO private keys handled - only relays signatures.
        
        Args:
            wallet_id: Wallet ID to send from
            authorization_signature: PRE-GENERATED signature from frontend
            transaction_data: Transaction parameters
            chain_id: Blockchain chain ID
            sponsor: Enable gas sponsorship
        
        Returns:
            Transaction result from Privy
        
        Raises:
            ValueError: If authorization_signature is missing
            Exception: If Privy API call fails
        """
        if not authorization_signature:
            raise ValueError("authorization_signature is required for frontend relay mode")
        
        # Construct request body (following Privy's official example)
        body = {
            "method": "eth_sendTransaction",
            "caip2": f"eip155:{chain_id}",
            "chain_type": "ethereum",
            "sponsor": sponsor,
            "params": {
                "transaction": transaction_data
            }
        }
        
        print("🌐 FRONTEND RELAY MODE: Using pre-signed authorization signature")
        print(f"🔍 Relaying to Privy API: {self.api_url}/v1/wallets/{wallet_id}/rpc")
        print(f"   Wallet ID: {wallet_id}")
        print(f"   Chain: eip155:{chain_id}")
        print(f"   Sponsor: {sponsor}")
        
        # Update headers with frontend's authorization signature
        headers = {
            **self.session.headers,
            "privy-authorization-signature": authorization_signature
        }
        
        # Send request to Privy
        try:
            # Log the full request for debugging (hiding sensitive data)
            print(f"📋 Request headers: {json.dumps({k: v[:20] + '...' if len(v) > 20 else v for k, v in headers.items()}, indent=2)}")
            print(f"📋 Request body: {json.dumps(body, indent=2)}")
            
            response = self.session.post(
                f"{self.api_url}/v1/wallets/{wallet_id}/rpc",
                headers=headers,
                json=body
            )
            
            print(f"📋 Response status: {response.status_code}")
            print(f"📋 Response: {response.text[:500] if response.text else 'No response body'}")
            
            response.raise_for_status()
            
            result = response.json()
            
            # Extract transaction hash from response
            # Privy can return different response formats
            if "result" in result:
                # Standard JSON-RPC format
                return {
                    "success": True,
                    "hash": result["result"],
                    "sponsored": sponsor
                }
            elif "data" in result and "hash" in result["data"]:
                # Privy's REST API format
                return {
                    "success": True,
                    "hash": result["data"]["hash"],
                    "sponsored": result.get("sponsored", sponsor),
                    "transaction_id": result["data"].get("transaction_id")
                }
            else:
                raise Exception(f"Unexpected response format: {result}")
                
        except requests.exceptions.RequestException as e:
            error_msg = f"Failed to relay transaction: {str(e)}"
            if hasattr(e, 'response') and e.response is not None:
                try:
                    error_data = e.response.json()
                    error_detail = error_data.get('error', {})
                    if isinstance(error_detail, dict):
                        error_msg = f"Privy API error: {error_detail.get('message', str(e))}"
                    else:
                        error_msg = f"Privy API error: {error_detail}"
                    
                    # Add helpful context for common errors
                    if "No valid authorization signatures" in str(error_detail):
                        error_msg += f"\n💡 The frontend authorization signature doesn't match any registered session signer on wallet '{wallet_id}'."
                        error_msg += f"\n   1. Ensure you've added a session signer to the wallet"
                        error_msg += f"\n   2. Use the same private key that was registered as the session signer"
                        error_msg += f"\n   3. Verify the signature payload matches exactly what backend sends to Privy"
                except:
                    error_msg = f"Privy API error: {e.response.text}"
            raise Exception(error_msg)