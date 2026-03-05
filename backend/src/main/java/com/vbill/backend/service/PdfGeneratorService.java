package com.vbill.backend.service;

import com.itextpdf.text.*;
import com.itextpdf.text.pdf.PdfPCell;
import com.itextpdf.text.pdf.PdfPTable;
import com.itextpdf.text.pdf.PdfWriter;
import com.vbill.backend.model.Invoice;
import com.vbill.backend.model.InvoiceItem;
import org.springframework.stereotype.Service;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.text.SimpleDateFormat;

@Service
public class PdfGeneratorService {

    public InputStream generateInvoicePdf(Invoice invoice) {
        Document document = new Document();
        ByteArrayOutputStream out = new ByteArrayOutputStream();

        try {
            PdfWriter.getInstance(document, out);
            document.open();

            // Config
            Font titleFont = FontFactory.getFont(FontFactory.HELVETICA_BOLD, 20);
            Font headerFont = FontFactory.getFont(FontFactory.HELVETICA_BOLD, 12);
            Font normalFont = FontFactory.getFont(FontFactory.HELVETICA, 10);
            SimpleDateFormat sdf = new SimpleDateFormat("dd-MM-yyyy");

            // Header Section
            Paragraph title = new Paragraph("TAX INVOICE", titleFont);
            title.setAlignment(Element.ALIGN_CENTER);
            document.add(title);
            document.add(new Paragraph(" "));

            document.add(new Paragraph("Invoice No: " + (invoice.getInvoiceNumber() != null ? invoice.getInvoiceNumber() : "INV-"+invoice.getId()), normalFont));
            document.add(new Paragraph("Date: " + (invoice.getIssueDate() != null ? sdf.format(invoice.getIssueDate()) : ""), normalFont));
            document.add(new Paragraph(" "));

            // Customer Info
            if (invoice.getCustomer() != null) {
                document.add(new Paragraph("Billed To:", headerFont));
                document.add(new Paragraph("Name: " + invoice.getCustomer().getName(), normalFont));
                if (invoice.getCustomer().getGstNumber() != null) {
                    document.add(new Paragraph("GSTIN: " + invoice.getCustomer().getGstNumber(), normalFont));
                }
                document.add(new Paragraph(" "));
            }

            // Items Table
            PdfPTable table = new PdfPTable(6);
            table.setWidthPercentage(100);
            table.setWidths(new int[]{4, 2, 2, 2, 2, 3});

            // Table Headers
            String[] headers = {"Description", "Qty", "Price", "GST%", "Tax", "Total"};
            for (String header : headers) {
                PdfPCell cell = new PdfPCell(new Phrase(header, headerFont));
                cell.setBackgroundColor(BaseColor.LIGHT_GRAY);
                cell.setPadding(5);
                table.addCell(cell);
            }

            // Table Rows
            if (invoice.getItems() != null) {
                for (InvoiceItem item : invoice.getItems()) {
                    table.addCell(new Phrase(item.getItemDescription() != null ? item.getItemDescription() : "-", normalFont));
                    table.addCell(new Phrase(String.valueOf(item.getQuantity()), normalFont));
                    table.addCell(new Phrase(String.format("%.2f", item.getPricePerUnit()), normalFont));
                    table.addCell(new Phrase(String.format("%.1f", item.getGstPercentage()), normalFont));
                    table.addCell(new Phrase(String.format("%.2f", item.getTaxAmount()), normalFont));
                    table.addCell(new Phrase(String.format("%.2f", item.getTotalLineAmount()), normalFont));
                }
            }
            document.add(table);
            document.add(new Paragraph(" "));

            // Totals
            PdfPTable totalsTable = new PdfPTable(2);
            totalsTable.setWidthPercentage(50);
            totalsTable.setHorizontalAlignment(Element.ALIGN_RIGHT);

            addTotalRow(totalsTable, "Subtotal:", invoice.getSubtotalAmount(), normalFont);
            addTotalRow(totalsTable, "Total Tax:", invoice.getTotalTaxAmount(), normalFont);
            addTotalRow(totalsTable, "Net Payable:", invoice.getNetPayableAmount(), headerFont);

            document.add(totalsTable);

            document.close();
        } catch (DocumentException ex) {
            ex.printStackTrace();
        }

        return new ByteArrayInputStream(out.toByteArray());
    }

    private void addTotalRow(PdfPTable table, String label, Double value, Font font) {
        PdfPCell cell1 = new PdfPCell(new Phrase(label, font));
        cell1.setBorder(Rectangle.NO_BORDER);
        cell1.setHorizontalAlignment(Element.ALIGN_RIGHT);
        
        PdfPCell cell2 = new PdfPCell(new Phrase(value != null ? String.format("%.2f", value) : "0.00", font));
        cell2.setBorder(Rectangle.NO_BORDER);
        cell2.setHorizontalAlignment(Element.ALIGN_RIGHT);
        
        table.addCell(cell1);
        table.addCell(cell2);
    }
}
