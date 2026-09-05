const REQUIRED_STAMPS = 10; 

function doPost(e) {
  const lock = LockService.getScriptLock();
  lock.tryLock(10000);
  
  try {
    const sheet = SpreadsheetApp.getActiveSpreadsheet().getActiveSheet();
    
    let requestData;
    if (e.postData && e.postData.contents) {
      requestData = JSON.parse(e.postData.contents);
    } else {
      return createJsonResponse({ status: "error", message: "無效的請求資料" });
    }

    const action = requestData.action;
    
    // 0. 比對或建立使用者資料 (透過 姓名 + 電話)
    if (action === "getOrCreateUser") {
      const studentName = String(requestData.studentName).trim();
      const phone = String(requestData.phone).trim();
      
      const rows = sheet.getDataRange().getValues();
      
      // 比對既有資料 (試算表第2欄:姓名, 第3欄:電話, 第1欄:CardId)
      for (let i = 1; i < rows.length; i++) {
        const rowName = String(rows[i][1]).trim();
        const rowPhone = String(rows[i][2]).trim();
        if (rowName === studentName && rowPhone === phone) {
          return createJsonResponse({
            status: "success",
            cardId: rows[i][0]
          });
        }
      }
      
      // 資料庫查無此人，建立新卡號
      const newCardId = 'CARD-' + Math.random().toString(36).substr(2, 7).toUpperCase();
      // 新增一筆建卡紀錄：[CardId, 學生姓名, 電話, 關卡, 狀態, 時間]
      sheet.appendRow([newCardId, studentName, phone, "帳號建立", "有效", new Date()]);
      
      return createJsonResponse({
        status: "success",
        cardId: newCardId
      });
    }

    // 1. 寫入集章
    if (action === "addStamp") {
      const cardId = requestData.cardId;
      const club = requestData.club;
      
      const rows = sheet.getDataRange().getValues();
      let studentName = "";
      let phone = "";

      for (let i = 1; i < rows.length; i++) {
        if (rows[i][0] === cardId) {
          if (rows[i][4] === "已註銷") {
            return createJsonResponse({ status: "error", message: "此集章卡已被註銷！" });
          }
          studentName = rows[i][1];
          phone = rows[i][2];
        }
      }
      
      sheet.appendRow([cardId, studentName, phone, club, "有效", new Date()]);
      return createJsonResponse({ status: "success", message: "集章成功！" });
    }
    
    // 2. 查詢集章
    if (action === "getStamps") {
      const cardId = requestData.cardId;
      const rows = sheet.getDataRange().getValues();
      let clubs = [];
      let isCanceled = false;
      
      for (let i = 1; i < rows.length; i++) {
        if (rows[i][0] === cardId) {
          if (rows[i][4] === "已註銷") isCanceled = true;
          if (rows[i][3] && rows[i][3] !== "帳號建立") {
            clubs.push(rows[i][3]);
          }
        }
      }
      
      return createJsonResponse({
        status: "success",
        clubs: clubs,
        isCanceled: isCanceled,
        requiredStamps: REQUIRED_STAMPS
      });
    }
    
    // 3. 後台註銷
    if (action === "cancelCard") {
      const cardId = requestData.cardId;
      const rows = sheet.getDataRange().getValues();
      
      let userRows = [];
      let clubs = new Set();
      let isAlreadyCanceled = false;
      
      for (let i = 1; i < rows.length; i++) {
        if (rows[i][0] === cardId) {
          if (rows[i][4] === "已註銷") isAlreadyCanceled = true;
          if (rows[i][3] && rows[i][3] !== "帳號建立") {
            clubs.add(rows[i][3]);
          }
          userRows.push(i + 1);
        }
      }
      
      if (isAlreadyCanceled) {
        return createJsonResponse({ status: "error", message: "此卡號已重複兌換！" });
      }
      
      if (clubs.size < REQUIRED_STAMPS) {
        return createJsonResponse({ 
          status: "error", 
          message: `未達標！目前已集 ${clubs.size}/${REQUIRED_STAMPS} 個。` 
        });
      }
      
      userRows.forEach(rowIndex => sheet.getRange(rowIndex, 5).setValue("已註銷"));
      return createJsonResponse({ status: "success", message: "核對成功！集章卡已註銷。" });
    }

    return createJsonResponse({ status: "error", message: "未知的 action 指令" });

  } catch (error) {
    return createJsonResponse({ status: "error", message: error.toString() });
  } finally {
    lock.releaseLock();
  }
}

function createJsonResponse(data) {
  return ContentService.createTextOutput(JSON.stringify(data))
    .setMimeType(ContentService.MimeType.JSON);
}