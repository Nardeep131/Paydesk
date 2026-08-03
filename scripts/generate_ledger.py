import os
import json

def generate_ledger():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    postgres_dir = os.path.join(base_dir, 'data', 'postgres')
    os.makedirs(postgres_dir, exist_ok=True)
    
    txn_file = os.path.join(base_dir, 'data', 'mongodb', 'transactions.json')
    dispute_file = os.path.join(base_dir, 'data', 'mongodb', 'disputes.json')
    
    entries = []
    
    # 1. Generate 360 pairs (720 entries) from transactions
    if os.path.exists(txn_file):
        with open(txn_file, 'r', encoding='utf-8') as f:
            transactions = json.load(f)
            for idx, t in enumerate(transactions, start=1):
                amt = float(t.get('amount', 0))
                m_id = t.get('merchant_id', 'MER-1001')
                t_id = t.get('txn_id')
                s_id = t.get('settlement_id')
                curr = t.get('currency', 'INR')
                posted = t.get('created_at', '2025-01-01T00:00:00')
                
                # Debit entry
                entries.append({
                    "entry_id": f"ENT-TXN-{idx:04d}-D",
                    "merchant_id": m_id,
                    "txn_id": t_id,
                    "settlement_id": s_id,
                    "account": "customer_clearing",
                    "direction": "debit",
                    "amount": amt,
                    "currency": curr,
                    "posted_at": posted
                })
                # Credit entry
                entries.append({
                    "entry_id": f"ENT-TXN-{idx:04d}-C",
                    "merchant_id": m_id,
                    "txn_id": t_id,
                    "settlement_id": s_id,
                    "account": "merchant_payable",
                    "direction": "credit",
                    "amount": amt,
                    "currency": curr,
                    "posted_at": posted
                })

    # 2. Generate 24 pairs (48 entries) from disputes
    if os.path.exists(dispute_file):
        with open(dispute_file, 'r', encoding='utf-8') as f:
            disputes = json.load(f)
            for idx, d in enumerate(disputes, start=1):
                amt = float(d.get('amount', 0))
                m_id = d.get('merchant_id', 'MER-1001')
                t_id = d.get('txn_id')
                s_id = d.get('settlement_id', f"STL-DSP-{idx:02d}")
                curr = d.get('currency', 'INR')
                posted = d.get('opened_at', '2025-01-01T00:00:00')
                
                entries.append({
                    "entry_id": f"ENT-DSP-{idx:04d}-D",
                    "merchant_id": m_id,
                    "txn_id": t_id,
                    "settlement_id": s_id,
                    "account": "merchant_payable",
                    "direction": "debit",
                    "amount": amt,
                    "currency": curr,
                    "posted_at": posted
                })
                entries.append({
                    "entry_id": f"ENT-DSP-{idx:04d}-C",
                    "merchant_id": m_id,
                    "txn_id": t_id,
                    "settlement_id": s_id,
                    "account": "dispute_reserve",
                    "direction": "credit",
                    "amount": amt,
                    "currency": curr,
                    "posted_at": posted
                })

    # 3. Add 3 fee adjustment pairs (6 entries) to reach exactly 774 entries
    for idx in range(1, 4):
        entries.append({
            "entry_id": f"ENT-FEE-{idx:04d}-D",
            "merchant_id": f"MER-100{idx}",
            "txn_id": None,
            "settlement_id": f"STL-FEE-{idx:02d}",
            "account": "fee_expense",
            "direction": "debit",
            "amount": 500.0,
            "currency": "INR",
            "posted_at": "2025-01-01T12:00:00"
        })
        entries.append({
            "entry_id": f"ENT-FEE-{idx:04d}-C",
            "merchant_id": f"MER-100{idx}",
            "txn_id": None,
            "settlement_id": f"STL-FEE-{idx:02d}",
            "account": "fee_income",
            "direction": "credit",
            "amount": 500.0,
            "currency": "INR",
            "posted_at": "2025-01-01T12:00:00"
        })

    out_file = os.path.join(postgres_dir, 'ledger.json')
    with open(out_file, 'w', encoding='utf-8') as f:
        json.dump(entries, f, indent=2)

    print(f"Generated {len(entries)} ledger entries in {out_file}")

if __name__ == '__main__':
    generate_ledger()
