package com.vbill.backend.controller;

import com.vbill.backend.model.Invoice;
import com.vbill.backend.model.InvoiceItem;
import com.vbill.backend.repository.InvoiceRepository;
import com.vbill.backend.service.PdfGeneratorService;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.io.InputStream;
import java.util.List;
import java.util.Optional;

@RestController
@RequestMapping("/api/invoices")
@CrossOrigin(origins = "http://localhost:5173")
public class InvoiceController {

    @Autowired
    private InvoiceRepository invoiceRepository;

    @Autowired
    private PdfGeneratorService pdfGeneratorService;

    @GetMapping
    public List<Invoice> getAllInvoices() {
        return invoiceRepository.findAll();
    }

    @GetMapping("/{id}")
    public ResponseEntity<Invoice> getInvoiceById(@PathVariable Long id) {
        Optional<Invoice> invoice = invoiceRepository.findById(id);
        return invoice.map(ResponseEntity::ok).orElseGet(() -> ResponseEntity.notFound().build());
    }

    @PostMapping
    public Invoice createInvoice(@RequestBody Invoice invoice) {
        // Calculate totals before saving
        double subtotal = 0.0;
        double totalTax = 0.0;

        if (invoice.getItems() != null) {
            for (InvoiceItem item : invoice.getItems()) {
                item.setInvoice(invoice);
                double lineAmount = item.getQuantity() * item.getPricePerUnit();
                double taxAmount = lineAmount * (item.getGstPercentage() / 100);
                
                item.setLineAmount(lineAmount);
                item.setTaxAmount(taxAmount);
                item.setTotalLineAmount(lineAmount + taxAmount);
                
                subtotal += lineAmount;
                totalTax += taxAmount;
            }
        }

        invoice.setSubtotalAmount(subtotal);
        invoice.setTotalTaxAmount(totalTax);
        invoice.setNetPayableAmount(subtotal + totalTax);

        return invoiceRepository.save(invoice);
    }

    @GetMapping("/{id}/pdf")
    public ResponseEntity<byte[]> downloadInvoicePdf(@PathVariable Long id) {
        Optional<Invoice> optionalInvoice = invoiceRepository.findById(id);
        if (optionalInvoice.isEmpty()) {
            return ResponseEntity.notFound().build();
        }

        Invoice invoice = optionalInvoice.get();
        InputStream inputStream = pdfGeneratorService.generateInvoicePdf(invoice);
        try {
            byte[] pdfBytes = inputStream.readAllBytes();
            String invoiceNumber = invoice.getInvoiceNumber() != null ? invoice.getInvoiceNumber() : "INV-" + invoice.getId();
            return ResponseEntity.ok()
                    .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=invoice-" + invoiceNumber + ".pdf")
                    .contentType(MediaType.APPLICATION_PDF)
                    .body(pdfBytes);
        } catch (Exception e) {
            return ResponseEntity.internalServerError().build();
        }
    }
}
