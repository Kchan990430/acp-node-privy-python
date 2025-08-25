# virtuals_acp/configs.py
from dataclasses import dataclass
from typing import Literal, Optional

ChainEnv = Literal["base-sepolia", "base"]

@dataclass
class ACPContractConfig:
    chain_env: ChainEnv
    rpc_url: str
    chain_id: int
    contract_address: str
    payment_token_address: str
    payment_token_decimals: int
    acp_api_url: str
    # Legacy Alchemy fields (kept for backward compatibility)
    alchemy_policy_id: str
    alchemy_base_url: str
    # New Privy fields
    privy_app_id: Optional[str] = None
    privy_app_secret: Optional[str] = None
    privy_wallet_id: Optional[str] = None
    # Pimlico fields for gas sponsorship
    pimlico_bundler_url: Optional[str] = None
    pimlico_paymaster_url: Optional[str] = None
    # Feature flags
    enable_gas_sponsorship: bool = False
    use_privy: bool = False  # Toggle between Alchemy and Privy

# Configuration for Base Sepolia
BASE_SEPOLIA_CONFIG = ACPContractConfig(
    chain_env="base-sepolia",
    rpc_url="https://sepolia.base.org",
    chain_id=84532,
    contract_address="0x8Db6B1c839Fc8f6bd35777E194677B67b4D51928",
    payment_token_address="0x036CbD53842c5426634e7929541eC2318f3dCF7e",
    payment_token_decimals=6,
    alchemy_base_url="https://alchemy-proxy.virtuals.io/api/proxy/wallet",
    alchemy_policy_id="186aaa4a-5f57-4156-83fb-e456365a8820",
    acp_api_url="https://acpx.virtuals.gg/api",
    # Privy configuration (optional - will be set via environment variables)
    privy_app_id=None,  # Set via PRIVY_APP_ID env var
    privy_app_secret=None,  # Set via PRIVY_APP_SECRET env var
    privy_wallet_id=None,  # Set via PRIVY_WALLET_ID env var
    # Pimlico configuration for gas sponsorship
    pimlico_bundler_url="https://api.pimlico.io/v2/base-sepolia/rpc?apikey=YOUR_API_KEY",
    pimlico_paymaster_url="https://api.pimlico.io/v2/base-sepolia/rpc?apikey=YOUR_API_KEY",
    enable_gas_sponsorship=False,  # Enable via env var or config
    use_privy=False,  # Set to True to use Privy instead of Alchemy
)

# Configuration for Base Mainnet
BASE_MAINNET_CONFIG = ACPContractConfig(
    chain_env="base",
    rpc_url="https://mainnet.base.org", 
    chain_id=8453,
    contract_address="0x6a1FE26D54ab0d3E1e3168f2e0c0cDa5cC0A0A4A",
    payment_token_address="0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
    payment_token_decimals=6,
    alchemy_base_url="https://alchemy-proxy-prod.virtuals.io/api/proxy/wallet",
    alchemy_policy_id="186aaa4a-5f57-4156-83fb-e456365a8820",
    acp_api_url="https://acpx.virtuals.io/api", # PROD
    # Privy configuration (optional - will be set via environment variables)
    privy_app_id=None,  # Set via PRIVY_APP_ID env var
    privy_app_secret=None,  # Set via PRIVY_APP_SECRET env var
    privy_wallet_id=None,  # Set via PRIVY_WALLET_ID env var
    # Pimlico configuration for gas sponsorship
    pimlico_bundler_url="https://api.pimlico.io/v2/base/rpc?apikey=YOUR_API_KEY",
    pimlico_paymaster_url="https://api.pimlico.io/v2/base/rpc?apikey=YOUR_API_KEY",
    enable_gas_sponsorship=False,  # Enable via env var or config
    use_privy=False,  # Set to True to use Privy instead of Alchemy
)

# Define the default configuration for the SDK
# For a production-ready SDK, this would typically be BASE_MAINNET_CONFIG.
# For initial development/testing, BASE_SEPOLIA_CONFIG might be more appropriate.
DEFAULT_CONFIG = BASE_MAINNET_CONFIG 
# Or: DEFAULT_CONFIG = BASE_SEPOLIA_CONFIG
