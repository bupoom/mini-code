import re
import csv
import io

def read_bank_data_from_file(filename='data.txt'):
    try:
        with open(filename, 'r', encoding='utf-8') as file:
            return file.read()
    except FileNotFoundError:
        print(f"ไม่พบไฟล์ {filename}")
        return None
    except Exception as e:
        print(f"เกิดข้อผิดพลาดในการอ่านไฟล์: {e}")
        return None

def parse_bank_statement_v2(text):
    """
    แยกข้อมูลจากสำเนาบัญชีธนาคาร format ใหม่
    """
    lines = text.strip().split('\n')
    transactions = []
    
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        
        if not line:
            i += 1
            continue
            
        # Pattern: วันที่ รายการ จำนวนเงิน ยอดคงเหลือ รหัส
        date_pattern = r'^(\d{2}/\d{2}/\d{2})\s+'
        match = re.match(date_pattern, line)
        
        if match:
            date_str = match.group(1)
            remaining = line[match.end():].strip()
            
            # หาตัวเลขทั้งหมดในบรรทัด
            amounts = re.findall(r'(\d{1,3}(?:,\d{3})*\.\d{0,2})', remaining)
            
            if len(amounts) >= 2:
                transaction_amount = amounts[0].replace(',', '')
                balance = amounts[1].replace(',', '')
                
                # กำหนดประเภทและรายรับ/รายจ่าย
                if 'เงินโอนเข้า' in remaining:
                    transaction_type = "รายรับ"
                    income = transaction_amount
                    expense = ""
                else:
                    transaction_type = "รายจ่าย"
                    income = ""
                    expense = transaction_amount
                
                # ดึงรายละเอียด (ลบตัวเลขออก)
                details = remaining
                for amount in amounts:
                    details = details.replace(amount, '', 1)
                details = re.sub(r'\s+', ' ', details).strip()
                
                # ดูบรรทัดถัดไป (เวลา)
                time_str = ""
                if i + 1 < len(lines) and re.match(r'^\d{2}:\d{2}', lines[i + 1].strip()):
                    time_str = lines[i + 1].strip()
                    i += 1  # ข้ามบรรทัดเวลา
                
                # ดูบรรทัดถัดไป (รายละเอียดเพิ่มเติม)
                additional_info = ""
                if i + 1 < len(lines) and not re.match(date_pattern, lines[i + 1].strip()):
                    additional_info = lines[i + 1].strip()
                    i += 1  # ข้ามบรรทัดรายละเอียด
                
                transactions.append({
                    'วันที่': date_str,
                    'เวลา': time_str,
                    'ประเภท': transaction_type,
                    'รายรับ': income,
                    'รายจ่าย': expense,
                    'รายละเอียด': details,
                    'รายละเอียดเพิ่มเติม': additional_info,
                    'ยอดคงเหลือ': balance
                })
        
        i += 1
    
    return transactions

def export_to_csv_v2(transactions, filename='bank_statement_v2.csv'):
    """
    Export ข้อมูลเป็น CSV
    """
    if not transactions:
        return "ไม่มีข้อมูลรายการ"
    
    fieldnames = ['วันที่', 'เวลา', 'ประเภท', 'รายรับ', 'รายจ่าย', 'รายละเอียด', 'รายละเอียดเพิ่มเติม', 'ยอดคงเหลือ']
    
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=fieldnames, lineterminator='\n')
    writer.writeheader()
    writer.writerows(transactions)
    
    return output.getvalue()

# ทดสอบ
if __name__ == "__main__":
    bank_data = read_bank_data_from_file("KrungThai")
    transactions = parse_bank_statement_v2(bank_data)
    
    print(f"พบรายการ: {len(transactions)} รายการ\n")
    
    # แสดงผล
    for i, trans in enumerate(transactions[:3], 1):  # แสดงแค่ 3 รายการแรก
        print(f"{i}. {trans['วันที่']} {trans['เวลา']} | {trans['ประเภท']}")
        print(f"   จำนวน: รับ {trans['รายรับ']} จ่าย {trans['รายจ่าย']}")
        print(f"   ยอดคงเหลือ: {trans['ยอดคงเหลือ']}")
        print(f"   รายละเอียด: {trans['รายละเอียด']}\n")
    
    # CSV Output
    print("="*50)
    print("CSV OUTPUT:")
    print("="*50)
    print(export_to_csv_v2(transactions))

    with open('bank_statement.csv', 'w', encoding='utf-8') as f:
        f.write(export_to_csv_v2(transactions))
    print("บันทึกไฟล์ bank_statement.csv เรียบร้อยแล้ว")
