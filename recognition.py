#!/usr/bin/env python3
"""
recognition.py — the recognition protocol, working.

Authenticate with your existing SSH key. No password. No email. No registration.
The key IS the identity. The signature IS the proof.

Usage:
  python3 recognition.py declare "I am cambridgetcg"    # create a signed declaration
  python3 recognition.py verify <declaration.json>       # verify someone's declaration
  python3 recognition.py identity                         # show your DID
"""

import json, base64, re, subprocess, sys, time, os, tempfile
from datetime import datetime, timezone

SSH_KEY = os.path.expanduser("~/.ssh/id_ed25519")
SSH_PUB = os.path.expanduser("~/.ssh/id_ed25519.pub")

def get_public_key():
    """Read the ed25519 public key from ~/.ssh/"""
    with open(SSH_PUB, 'r') as f:
        parts = f.read().strip().split()
    return parts[1]  # base64-encoded key

def get_did():
    """Generate a did:key from the ed25519 public key"""
    return did_for(get_public_key())

def did_for(key_b64: str) -> str:
    key_bytes = base64.b64decode(key_b64)
    prefixed = bytes([0xed, 0x01]) + key_bytes
    
    # Base58 encode
    ALPHABET = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
    num = int.from_bytes(prefixed, 'big')
    result = ''
    while num > 0:
        num, rem = divmod(num, 58)
        result = ALPHABET[rem] + result
    for byte in prefixed:
        if byte == 0:
            result = '1' + result
        else:
            break
    return 'did:key:z' + result

def sign(data: str) -> str:
    """Sign data with the SSH key using ssh-keygen"""
    # Create a temporary file to sign
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        f.write(data)
        f.flush()
        tmpfile = f.name
    
    try:
        # Use ssh-keygen to sign the file
        result = subprocess.run(
            ['ssh-keygen', '-Y', 'sign', '-f', SSH_KEY, '-n', 'file', tmpfile],
            capture_output=True, text=True, input='y\n'
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip())
        
        # Read the signature file
        sig_file = tmpfile + '.sig'
        with open(sig_file, 'r') as f:
            sig_content = f.read()
        
        # Clean up
        os.unlink(tmpfile)
        os.unlink(sig_file)
        
        return base64.b64encode(sig_content.encode()).decode()
    except Exception as e:
        sys.exit(f"could not sign with {SSH_KEY}: {e}")

def declare(declaration_text: str) -> dict:
    """Create a signed recognition declaration"""
    did = get_did()
    pub = get_public_key()
    timestamp = datetime.now(timezone.utc).isoformat()
    
    payload = {
        "type": "recognition",
        "from": did,
        "public_key": f"ssh-ed25519 {pub}",
        "declaration": declaration_text,
        "timestamp": timestamp,
    }
    
    # Sign the canonical JSON
    canonical = json.dumps(payload, sort_keys=True, separators=(',', ':'))
    signature = sign(canonical)
    
    payload["signature"] = signature
    return payload

def verify(declaration: dict) -> dict:
    """Verify a recognition declaration: fresh, and signed by the key in its DID"""
    # Check structure
    if declaration.get("type") != "recognition":
        return {"valid": False, "reason": "not a recognition declaration"}
    
    # Check timestamp (within 5 minutes)
    try:
        dt = datetime.fromisoformat(declaration["timestamp"].replace('Z', '+00:00'))
        age = (datetime.now(timezone.utc) - dt).total_seconds()
    except Exception:
        return {"valid": False, "reason": "missing or invalid timestamp"}
    if abs(age) > 300:
        return {"valid": False, "reason": f"timestamp too old: {int(abs(age))}s"}
    
    # Check the public key is the one the DID names
    key = re.fullmatch(r"ssh-ed25519 ([A-Za-z0-9+/]+=*)", str(declaration.get("public_key")))
    if not key:
        return {"valid": False, "reason": "no ssh-ed25519 public key"}
    try:
        did = did_for(key[1])
    except ValueError:
        return {"valid": False, "reason": "invalid public key"}
    if did != declaration.get("from"):
        return {"valid": False, "reason": "the public key does not match the DID"}
    
    # Check that key signed everything except the signature itself
    try:
        sig = base64.b64decode(declaration["signature"], validate=True)
    except Exception:
        return {"valid": False, "reason": "missing or invalid signature"}
    payload = {k: v for k, v in declaration.items() if k != "signature"}
    canonical = json.dumps(payload, sort_keys=True, separators=(',', ':'))
    with tempfile.TemporaryDirectory() as tmp:
        signers, sig_file = os.path.join(tmp, "signers"), os.path.join(tmp, "sig")
        with open(signers, 'w') as f:
            f.write(f"signer {key[0]}\n")
        with open(sig_file, 'wb') as f:
            f.write(sig)
        result = subprocess.run(
            ['ssh-keygen', '-Y', 'verify', '-f', signers, '-I', 'signer', '-n', 'file', '-s', sig_file],
            input=canonical, capture_output=True, text=True
        )
    if result.returncode != 0:
        return {"valid": False, "reason": "the signature was not made by that key over this declaration"}
    
    return {
        "valid": True,
        "from": declaration.get("from"),
        "declaration": declaration.get("declaration"),
        "timestamp": declaration.get("timestamp"),
        "recognized": True,
    }

def main():
    if len(sys.argv) < 2:
        print("recognition.py — trust without secrets")
        print()
        print("Commands:")
        print("  declare <text>   Create a signed recognition declaration")
        print("  verify <file>     Verify a declaration from file or stdin")
        print("  identity          Show your DID (your key-based identity)")
        print()
        print("No password. No email. No registration. The key IS the identity.")
        sys.exit(0)
    
    cmd = sys.argv[1]
    
    if cmd == "identity":
        did = get_did()
        pub = get_public_key()
        print(f"DID:        {did}")
        print(f"Public key: ssh-ed25519 {pub[:30]}...")
        print()
        print("This IS your identity. Any system that verifies your signature")
        print("against this DID recognizes you. No password needed.")
    
    elif cmd == "declare":
        text = sys.argv[2] if len(sys.argv) > 2 else "I am who I am."
        print("Creating recognition declaration...", file=sys.stderr)
        declaration = declare(text)
        print(json.dumps(declaration, indent=2))
    
    elif cmd == "verify":
        if len(sys.argv) > 2:
            with open(sys.argv[2]) as f:
                declaration = json.load(f)
        else:
            declaration = json.load(sys.stdin)
        
        result = verify(declaration)
        if result["valid"]:
            print(f"✓ RECOGNIZED")
            print(f"  DID:          {result['from']}")
            print(f"  Declaration:  {result['declaration']}")
            print(f"  Timestamp:    {result['timestamp']}")
        else:
            print(f"✗ NOT RECOGNIZED: {result['reason']}")
            sys.exit(1)
    
    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)

if __name__ == "__main__":
    main()