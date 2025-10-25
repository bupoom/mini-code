import re
import csv
import io
from datetime import datetime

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

def parse_bank_statement(text):
    lines = text.strip().split('\n')
    transactions = []
    
    count_line = -1
    
    for i, line in enumerate(lines):
        line = line.strip()
        if not line or 'ยอดยกมา' in line:
            continue
            
        # Pattern สำหรับแยกข้อมูลแต่ละรายการ
        # create pattern ของวันและเวลา
        date_time_pattern = r'^(\d{2}-\d{2}-\d{2})\s+(\d{2}:\d{2})'
        
        match = re.match(date_time_pattern, line)

        if match:
            date_str = match.group(1)
            time_str = match.group(2)
            
            remaining = line[match.end():].strip()
            
            # pattern จำนวนเงิน
            amount_pattern = r'(\d{1,3}(?:,\d{3})*\.?\d{0,2})'
            amounts = re.findall(amount_pattern, remaining)
            
            amounts = [i for i in amounts if '.' in i] # ลบตัวเลขธรรมดาออก
            print(amounts)
            if len(amounts) == 2:
                transaction_amount = amounts[0].replace(',', '')
                balance = amounts[1].replace(',', '')
            elif len(amounts) == 1:
                transaction_amount = ''
                balance = amounts[0].replace(',', '')
            else :
                print("There is item that's contain more than three number ")

            # หาประเภทรายการ (รับ หรือ จ่าย)
            transaction_type = ""
            income = ""
            expense = ""
            
            # รายรับ               
            if any(keyword in remaining for keyword in ['รับโอนเงิน', 'รับโอนเงินผ่าน QR']):
                transaction_type = "รายรับ"
                income = transaction_amount
            # รายจ่าย
            elif any(keyword in remaining for keyword in ['โอนเงิน', 'ชําระเงิน']):
                transaction_type = "รายจ่าย" 
                expense = transaction_amount
            
            # แยกแหล่งและรายละเอียดเพิ่มเติม
            # ลบจำนวนเงินออกจากข้อความ
            details = remaining
            for amount in amounts:
                details = details.replace(amount, '', 1)
            
            # ทำความสะอาดรายละเอียด
            details = re.sub(r'\s+', ' ', details).strip()
            
            # แยก source และ additional_info
            source = ""
            additional_info = ""
            
            # หา source จากคำสำคัญ
            if 'K PLUS' in details:
                source = "K PLUS"
            elif 'EDC/K SHOP' in details:
                source = "EDC/K SHOP"
            elif 'พร้อมเพย์' in details:
                source = "พร้อมเพย์"
            
            # รายละเอียดเพิ่มเติม
            additional_info = details.replace(source, '').strip()
            
            # จัดการบรรทัดต่อเนื่อง (บรรทัดที่ไม่เริ่มด้วยวันที่)
            next_line_idx = i + 1
            while (next_line_idx < len(lines) and 
                   lines[next_line_idx].strip() and 
                   not re.match(date_time_pattern, lines[next_line_idx].strip())):
                additional_info += " " + lines[next_line_idx].strip()
                next_line_idx += 1
            
            # ทำความสะอาดรายละเอียดเพิ่มเติม
            additional_info = re.sub(r'\s+', ' ', additional_info).strip()
            transactions.append({
                'วันที่': date_str,
                'เวลา': time_str,
                'ประเภท': transaction_type,
                'รายรับ': income,
                'รายจ่าย': expense,
                'แหล่ง': source,
                'รายละเอียดเพิ่มเติม': additional_info,
                'ยอดคงเหลือ': balance
            })
            count_line += 1
        else: # ไม่มีวันที่เวลา
            if "ชําระเงิน" in line:
                amount_pattern = r'(\d{1,3}(?:,\d{3})*\.?\d{0,2})'
                amounts = re.findall(amount_pattern, line)[0]
                transactions[count_line]["ประเภท"] = "รายจ่าย"
                transactions[count_line]["รายจ่าย"] =  amounts
            else: 
                transactions[count_line]["รายละเอียดเพิ่มเติม"] = transactions[count_line]["รายละเอียดเพิ่มเติม"] + line
            

    return transactions

def export_to_csv(transactions, filename='bank_statement.csv'):
    """
    Export ข้อมูลเป็น CSV
    """
    if not transactions:
        print("ไม่มีข้อมูลรายการ")
        return
    
    fieldnames = ['วันที่', 'เวลา', 'ประเภท', 'รายรับ', 'รายจ่าย', 'แหล่ง', 'รายละเอียดเพิ่มเติม', 'ยอดคงเหลือ']
    
    # สร้าง CSV string
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=fieldnames, lineterminator='\n')
    writer.writeheader()
    writer.writerows(transactions)
    
    csv_content = output.getvalue()
    output.close()
    
    return csv_content


if __name__ == "__main__":
    print("กำลังแยกข้อมูล...")
    bank_data = read_bank_data_from_file("data")
    transactions = parse_bank_statement(bank_data)

    print(f"พบรายการทั้งหมด: {len(transactions)} รายการ")
    print("\nข้อมูลที่แยกได้:")
    
    # for i, trans in enumerate(transactions, 1):
    #     print(f"\n{i}. วันที่: {trans['วันที่']} เวลา: {trans['เวลา']}")
    #     print(f"   ประเภท: {trans['ประเภท']}")
    #     print(f"   รายรับ: {trans['รายรับ']} | รายจ่าย: {trans['รายจ่าย']}")
    #     print(f"   แหล่ง: {trans['แหล่ง']}")
    #     print(f"   รายละเอียด: {trans['รายละเอียดเพิ่มเติม']}")
    #     print(f"   ยอดคงเหลือ: {trans['ยอดคงเหลือ']}")
    
    # สร้าง CSV
    print("\n" + "="*50)
    print("CSV OUTPUT:")
    print("="*50)
    csv_output = export_to_csv(transactions)
    print(csv_output)
    

    with open('bank_statement.csv', 'w', encoding='utf-8') as f:
        f.write(csv_output)
    print("บันทึกไฟล์ bank_statement.csv เรียบร้อยแล้ว")