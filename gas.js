const REQUIRED_STAMPS = 5; 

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
    
    // 1. 寫入集章
    if (action === "addStamp") {
      const cardId = requestData.cardId;
      const club = requestData.club;
      
      const rows = sheet.getDataRange().getValues();
      for (let i = 1; i < rows.length; i++) {
        if (rows[i][0] === cardId && rows[i][2] === "已註銷") {
          return createJsonResponse({ status: "error", message: "此集章卡已被註銷！" });
        }
      }
      
      sheet.appendRow([cardId, club, "有效", new Date()]);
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
          if (rows[i][2] === "已註銷") isCanceled = true;
          clubs.push(rows[i][1]);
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
          if (rows[i][2] === "已註銷") isAlreadyCanceled = true;
          clubs.add(rows[i][1]);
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
      
      userRows.forEach(rowIndex => sheet.getRange(rowIndex, 3).setValue("已註銷"));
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