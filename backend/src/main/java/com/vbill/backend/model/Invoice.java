package com.vbill.backend.model;

import com.fasterxml.jackson.annotation.JsonManagedReference;
import jakarta.persistence.*;
import lombok.Data;
import java.util.Date;
import java.util.List;

@Entity
@Data
public class Invoice {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private String invoiceNumber;
    private Date issueDate;

    @ManyToOne
    @JoinColumn(name = "customer_id")
    private Customer customer;

    // Total amounts calculated based on items
    private Double subtotalAmount;
    private Double totalTaxAmount;
    private Double netPayableAmount;

    private String paymentStatus; // PAID, PENDING, CANCELLED

    @JsonManagedReference
    @OneToMany(mappedBy = "invoice", cascade = CascadeType.ALL, orphanRemoval = true)
    private List<InvoiceItem> items;
    
    @PrePersist
    protected void onCreate() {
        if(issueDate == null) issueDate = new Date();
    }
}
