workspace "FieldLedger" "Local field operations finance workspace" {
    model {
        accounts = person "Accounts" "Records expenses, reconciles sheets and records payments."
        auditor = person "Auditor" "Reviews evidence, policy exceptions and reports."
        signatory = person "Signatory" "Approves amounts for payment."
        fieldledger = softwareSystem "FieldLedger" "Tracks field expenses, wages, approvals and settlements." {
            browser = container "Browser workspace" "Role-specific registers, evidence review and reporting." "React and TypeScript"
            server = container "Application server" "Enforces roles and runs the document and Scanify workers in background threads." "Python, FastAPI and Uvicorn"
            ledger = container "Ledger database" "Stores claims, decisions, payments, job state and audit history." "SQLite" "Database"
            files = container "Original documents" "Stores uploaded evidence by content digest." "Local filesystem" "Database"
            ocr = container "OCR process" "Reads local scans and returns text for human review." "PaddleOCR or Tesseract"
        }
        scanify = softwareSystem "Scanify" "Source of field activity and work counts."
        accounts -> fieldledger "Reconciles field submissions"
        auditor -> fieldledger "Reviews evidence and exceptions"
        signatory -> fieldledger "Approves payments"
        fieldledger -> scanify "Retrieves work counts when configured" "HTTPS"
        accounts -> browser "Enters bills and reconciles sheets"
        auditor -> browser "Checks expense lines"
        signatory -> browser "Reviews approval requests"
        browser -> server "Sends authenticated requests and receives reports" "HTTP"
        server -> ledger "Reads and commits business transactions" "SQL"
        server -> files "Stores and retrieves source evidence"
        server -> ocr "Passes a temporary scan and reads the result" "Local subprocess"
        server -> scanify "Fetches employee and ULB work counts" "HTTPS"
    }
    views {
        systemContext fieldledger Context {
            include *
            autoLayout lr
        }
        container fieldledger Containers {
            include *
            autoLayout lr
        }
        styles {
            element "Person" {
                shape Person
            }
            element "Database" {
                shape Cylinder
            }
        }
    }
}
